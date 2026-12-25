---
name: film-day
description: Make the filming sheet for one filming day, to print or open on a phone, and close the day afterwards. Use when the person says "make the filming sheet for Thursday", "I'm filming tomorrow, what do I need?", "print my scripts", "what do I have to bring", "I filmed these", "I finished filming", or "which script is which in this recording". It is made only from scripts whose exact words the person approved. It does not write scripts; that is write-scripts.
---

# The filming day

The goal: the person walks into their filming day with one page that tells them what to set up,
what to bring and what to say. Call it the filming sheet, or their scripts.

Name the brand. If you are not sure which one, ask.

## 1. See where things stand

    .venv/bin/python factory.py shoot status --brand <id>

It says what is ready to film, what is not and why, and the next step. (On Windows the Python is
`.venv\Scripts\python.exe`.) If nothing is ready, say what is in the way. Writing and approving
scripts is `write-scripts`. Never approve words for them.

## 2. Make the sheet

Work out the date yourself from what they said ("Thursday"), and say which date you took it to be.
Every ready script goes on unless they choose.

    .venv/bin/python factory.py shoot make --brand <id> --date 2026-12-24

- To choose: `--batch "october week 1"`, or `--scripts "october week 1/01" "october week 1/03"`.
- `--preview` says what would be on it and saves nothing.
- Printing on A4 paper: add `--paper A4`.
- A second sheet on the same date needs `--name "thursday afternoon"`; otherwise the first is replaced.

Then tell them, in the chat and in plain words: how many videos are on it, which were left out and
why, and every `note:` line it printed (a picture plan that is out of date, a sign-off still needed,
a fact nobody could trace). None of that is printed on the sheet, so it is only heard if you say it.

Open the page or the PDF and look at it before you hand it over, if you can. It has three parts:
FILM is all the person on camera needs, EDIT is for whoever edits, POST is for posting. It is a
file in the brand's folder, under Studio, shoots. To read it on a phone or tablet they send
themselves that file. It needs no internet.

If a script changes after the sheet is made, make the sheet again.

## 3. After filming

Ask which ones they filmed. Only when they say so:

    .venv/bin/python factory.py shoot filmed --brand <id> --scripts "october week 1/01" "october week 1/03"

The board and the scripts list show the same answer. To undo it:
`factory.py scripts status --brand <id> --batch <name> --not-recorded 01`.

If the recording is in the brand's recordings and has a transcript (`make-clips` covers getting
one, and its cost), this suggests which script each stretch is:

    .venv/bin/python factory.py shoot takes --brand <id> --recording "<folder name>" --name 2026-12-24

It goes by shared words, so it is a suggestion. Say so, pass on the times, and let them confirm.
It marks nothing. A script said very differently shows as "no script matched": that does not mean
it was not filmed.
