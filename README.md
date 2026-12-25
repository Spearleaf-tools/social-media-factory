# Social Media Factory

A complete content system for your own brand, run on your computer by the AI assistant you choose:
Claude, ChatGPT (Codex), Google Antigravity (Gemini), Grok Build and others.

You tell it about your brand once. After that you ask for things in plain words:
"plan my week", "write LinkedIn posts about this", "make carousels for those", "turn this
recording into clips", "schedule the approved ones". It writes in **your** voice from **your**
material, shows you everything before anything goes out, and never makes up a fact.

Built by Spearleaf. Free to use, and yours to modify for your own work. Not to be shared, reused in another
product or resold. Agencies may use it for their own clients' work.

**New here? Start with the setup guide: in your Social Media Factory folder, open `guides`, then
double-click `start-here.html`.** Every step comes with the words to type, from installing to your first
approved post, and it helps you choose which AI to use. Every tool, with what to type, is in
`playbook.html`, beside it. Once you are set up, both are in the app under Help.

---

## What it does

| | |
|---|---|
| **Onboard a brand** | An interview (it can read your website first) that captures your voice, audience, offers, colours, rules and accounts |
| **Decide what to talk about** | Pillars, topics and a weekly plan from your own brand; talking points with web research; research into what is working |
| **Write** | Posts for each platform, short-form video scripts with teleprompter files, descriptions, long-form YouTube packages |
| **Record and clip** | A recording becomes a cut list, rough cuts, fine cuts and captioned variants; two-camera switching |
| **Make visuals** | Carousels, stat cards, note and quote styles, LinkedIn PDFs, thumbnails, slide decks, in your colours |
| **Approve** | One page on your own computer: approve, reject or edit. Nothing leaves your computer |
| **Post** | Schedule to your accounts, or save a ready-to-post folder and upload by hand |
| **Check results** | Did it go out, and how did it do |

## What it costs

The Social Media Factory is free. Some of the services it can use are not. **You need none of them to write
posts, make carousels, review them, and save a ready-to-post folder.**

| To do this | You need | What that costs |
|---|---|---|
| Use the Social Media Factory at all | One AI assistant that can work in a folder on your computer | Depends on the one you choose: some have a free plan with limits, others need a paid one. [Compare them](SERVICES.md#choosing-your-ai) |
| Write, make visuals, review, save a ready-to-post folder | nothing else | free |
| Schedule posts to your accounts | Metricool | Their **Advanced plan or higher** (the smaller plans have no API) |
| Turn recordings into clips | ElevenLabs | Pay as you go, about 22 cents per hour of audio |
| Research what is working | Apify | Free plan with a small monthly credit, then fractions of a cent per result |
| AI-made pictures (optional) | OpenAI | A separate developer account; roughly 2 to 5 cents per picture |

Your AI tells you the cost before you sign up for anything, and builds you a checklist of only
the accounts your choices need. Every service, its current price, how to limit what you spend and
step-by-step setup: **[SERVICES.md](SERVICES.md)**. It also lists exactly
[what leaves your computer](SERVICES.md#what-leaves-your-computer-and-what-costs-money).

---

## Install (about ten minutes, no technical knowledge needed)

**1. Choose your AI assistant.** Use the one you already have if it can work in a folder on your
computer. **[Choosing your AI](SERVICES.md#choosing-your-ai)** compares them in one table: what to install,
whether you need a paid plan, what to say first, how your keys are protected, and which ones we have
tried. Install it and sign in. An ordinary chat website can't run the Social Media Factory.

**2. Download the Social Media Factory.** Open the
[latest release](https://github.com/Spearleaf-tools/social-media-factory/releases/latest), and under
**Assets** download the file whose name starts with `social-media-factory`. Unzip it somewhere easy to
find, such as your Documents folder.
*On Windows, keep it near the top of your drive (for example `Documents\social-media-factory`).
Very long folder paths cause trouble on Windows.*

By downloading or using it, you agree to the [LICENSE](LICENSE).

**3. Open the folder in your AI.** Choose **Open folder** and pick the folder you just unzipped (in the
Claude app, that's in the **Code** tab). If it asks whether you trust the folder, say yes. If it asks you
to approve the folder's checks, say yes too: they help keep your keys private.

**4. Type:** `set this up`
(If the comparison gives your AI a different first message, type that instead.)
Your AI installs everything the Social Media Factory needs, inside this folder. It needs no admin password
and changes nothing else on your computer. The first time takes a few minutes because it
downloads about 450 MB (the part that draws your carousels is the big one). If you later ask for
video, it downloads roughly another 700 MB.

**5. Type:** `start`
Your AI asks about your brand (about fifteen minutes, skip anything you like), shows you your
first visuals in your own colours, and asks what you want to make.

That is the whole install. You never type a command, and you never paste a key into the chat.

### If something goes wrong

Type `check my setup`. Your AI runs a self-test that actually draws a card and, if you have the
video tools, makes and cuts a test video, then fixes what it finds.

- **On a work computer**, company security software sometimes blocks the downloads. Your AI will
  tell you exactly which websites your IT team needs to allow.
- **Windows is in beta.** Every piece is tested automatically on a clean Windows computer on
  every change (from a ZIP, in a folder with spaces and accents, with nothing pre-installed). It
  has not yet been run by many real people on many real laptops. If you hit a problem, say
  in the chat what you see.

### To remove it

First say `turn off everything that runs by itself, and remove the app icon`, if you added either: they live
outside the folder. Then delete the folder.

A few downloads it shares with other programs stay behind. They are safe to delete if nothing else uses them:
the page renderer (`ms-playwright`) and the speech model (`huggingface`) in your user cache folder, the browser
that draws motion titles (`hyperframes`, in the `.cache` folder in your home folder), and the private Python (a
folder called `uv`: in `.local/share` in your home folder on a Mac, in `AppData\Roaming` on Windows). On Windows,
if your folder had a very long path, there is also `AppData\Local\SocialMediaFactory`.

---

## Using it

Open the folder in your AI and say what you want. You can always just say **`start`**.

| Say something like | What happens |
|---|---|
| "onboard my brand" | The brand interview. Add a second brand the same way |
| "plan my week" | Topics from your pillars and your audience's real questions. You approve the topics before anything is written |
| "write posts about ..." | A different angle per platform, in your voice, checked against each platform's rules and your own |
| "make carousels for these" | Visuals in your colours and fonts |
| "let me review" | Opens the review page on your computer |
| "schedule the approved ones" | Shows you exactly what will go where and when, sends nothing until you say yes |
| "save them so I can post by hand" | A dated folder with each post's text and images, in posting order |
| "turn this recording into clips" | Transcript, cut list (you choose the clips), rough cuts, fine cuts, captioned variants |
| "I filmed this on two cameras" | Lines the two files up by their sound and makes one video that shows whoever is talking |
| "write me a video script" | A short-form script from your own material, with a clean teleprompter file |
| "package this YouTube video" | Titles, a description with chapters, thumbnails and a slide deck, checked against your own facts |
| "test my shorts before I promote them" | Optional: a short goes to TikTok first, and only the ones that earn their views move on to your other accounts |
| "what's working on YouTube for ..." | Research, with the cost shown before it runs |
| "did my posts go out?" | Checks the schedule for anything the networks refused, and shows the numbers |

Everything it can do, section by section, with who on a team might own each part: **[GUIDE.md](GUIDE.md)**.

## The promises it keeps

- **It never invents.** No made-up facts, numbers, quotes, customers or results. It writes from
  your files and what you tell it. Anything it cannot trace is labelled unverified, and you decide.
- **Nothing goes out without your yes.** A preview sends nothing at all. You approve exact words
  and images; if they change, you approve again.
- **There is no default brand.** Every action names the brand, so one brand's words cannot reach
  another brand's accounts.
- **Your brand stays on your computer.** The `Client` folder is kept out of version control on
  purpose. Your keys live in one file that is never uploaded, and your AI is told
  not to read it. What your AI does read goes to the company that runs it.
- **It tells you the cost first.**

## Your keys

You only need keys for the paid services you choose. Your AI opens a file called `keys.env` for
you; you paste each key after its equals sign, save, and say "done". Never paste a key into the
chat. If you already keep keys in Doppler, the Social Media Factory can read them from there instead.

Most AI assistants can run a check that stops a command that would show a key. In some it's on once
you trust the folder, in some you have to approve it, and in some there is none. **Before you add a key,
look up yours in [Choosing your AI](SERVICES.md#choosing-your-ai).** You can also
[keep your keys out of the folder](HELP.md#keep-your-keys-out-of-the-folder).

## Updating

**First, in the old folder,** say `turn off everything that runs by itself, and remove the app icon`, if you
added either. They belong to that folder and would keep opening it. Switch them on again in the new one.

Download the newest file from the
[latest release](https://github.com/Spearleaf-tools/social-media-factory/releases/latest), unzip it, and
copy your `Client` folder and your `keys.env` file from the old folder into the new one. Then type
`set this up` once.

To report a security problem, see [SECURITY.md](.github/SECURITY.md). Never put a key in an issue.

**If you copied your keys file, or you're opening the folder in a different AI than before,
[check your key protection](HELP.md#check-your-key-protection) first.** An approval you gave for the old
folder, or in the old AI, doesn't carry over. Once the new folder works, delete the old one, so there's
no second copy of your keys.

## Licence and credit

Free to use, including for client work, and you may modify your copy as you see fit. You may not pass it on,
reuse any part of it in something else, sell it or put your own terms on it. What you make with it is yours.
By downloading or using it, you agree to these terms. See [LICENSE](LICENSE) and [THIRD-PARTY-NOTICES.md](guides/THIRD-PARTY-NOTICES.md).

Built by Spearleaf.
