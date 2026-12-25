---
name: save-brand
description: Give a brand or client its own private, backed-up home online, save the day's work there, or bring a brand onto another computer. Use when the person says "back up my brand", "save this client's work", "is this backed up", "what happens if my laptop dies", "put my client on my other computer", "share this one client with my teammate", "sync my work", or asks whether updating or improving the Social Media Factory could send their clients to anyone.
---

# A brand's private home

Two things live in this folder, and they never travel together:

- **The Social Media Factory itself** (the tools). It gets better through updates.
- **Each brand** (`Client/<brand>`). An update never sends it anywhere. Without a home, it exists only on
  this computer.

A home is a private online copy of one brand, on GitHub or a similar service. One for each brand, so a teammate
can be given one client and never see the others.

## How to run this conversation

- **You run every command.** Say "its private home", not "repo".
- **Always name the brand.** Preview first (no `--confirm`), say what would be saved, then ask.
- **A yes to give a brand a home is also a yes to save to it.** After that, save at the end of any session that
  changed the brand, and say so in one line. If they say not to, stop.
- **Never make a home public,** and never help around a refusal. Each one protects them.

## Is it backed up?

`factory.py backup` lists every brand: when it was last saved, and what is waiting. Lead with any brand
that has no home.

## Give a brand a home

Before anything is made, tell them:

- **They need an account** on GitHub or a similar service. You can't confirm from here what it costs: have them check
  its price page before they sign up.
- **What the home will hold:** everything in the brand's folder except what's listed next. That is their settings,
  their own words, the material files they gave during onboarding (also any they marked "don't use"), their photos and
  proof, the brand summary, and finished posts and pictures.
- **What never goes:** video, sound, any file over 50 MB, the thinking journal, the keys file, and any other file whose
  name says it holds a key. Keynote presentations do go, although their names end in `.key` too.

Making the empty home (step 1) is the first step that touches the internet, so get their yes before it. The preview
in step 2 only names the address: say what would be saved in your own words, from the list above.

1. They need an empty, **private** repo. If the `gh` program is installed and signed in, offer to make it:
   `gh repo create OWNER/NAME --private`. Otherwise they make one on github.com: New repository, Private, nothing
   ticked. Look at who else is in that GitHub organization first, and say who would be able to see it.
2. `factory.py backup --brand ID --to ADDRESS` is the preview. Add `--confirm` after their yes.

## Save

`factory.py backup --brand ID --confirm`. Read out what stayed behind: video, sound, files over 50 MB and the
thinking journal are never in the home. Those belong in their own cloud storage.

If it says another computer changed the same lines, nothing was lost. Compare the two versions with the person, ask
which words are right, and only then join them.

## Two computers, one list

The proof library and the record of written posts are one file, `Studio/registry.db`. When two computers both added to it,
the save stops and says so. Nothing is lost. Tell them that, and join the two like this, inside `Client/<brand>`:

1. Copy `Studio/registry.db` to `Studio/registry-this-computer.db`. That copy stays, and is saved with the rest.
2. `git merge origin/main` stops on that one file. If it names others too, settle those with the person first.
3. `git checkout --theirs Studio/registry.db`, then `git add Studio`, then `git commit --no-edit`. The brand now has the
   other computer's list.
4. Read the `proof` and `posts_written` tables in the copy (SQLite). Show the person each proof item the brand's list
   doesn't have, and add it with `factory.py proof add`, word for word. It gets a new number, so change the old number
   wherever a post or script made on this computer names it.
5. Save again as above.

From then on, have them save on one computer before they work on the other.

## The private library

The library of sources (`Client/_library`) is not a brand, but it gets a home the same way, its own private one:
use `--brand _library` with `--to`, then `--confirm` to save, `--from` on another computer. It holds other
people's work, so say who could see it before making it. A file over 50 MB stays behind and is named.

## Another computer, or a teammate

They get access to that one private repo, install the Social Media Factory, then:
`factory.py backup --brand ID --from ADDRESS --confirm`. The keys file does not travel: each computer has its own.

## "I improved the tools while working on a client. How do others get that?"

The improvement is in the tools, the client's work is in the client's home, and each is sent on its own. Put a
general rule in the tools only when it holds no client's name, words or numbers. What one client needs goes in that
brand's own settings.
