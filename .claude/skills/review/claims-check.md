# The claims check, step by step

It sets each claim in a draft beside everything the person is on record saying. You judge; the command finds the
passages, proves your quotes, applies the rules and keeps the record. It is free, reads only this computer and never
changes a draft. It asks whether the words agree with the person. It does not ask whether they are true in the world.

## 1. Know what is on record

`factory.py claims record --brand <id>` counts what counts as their words and lists what does **not**, with the reason.
Fix what you can before relying on it:

- **A recording where nobody matches the brand's people:** name the voices (**make-clips**), or add the person to the
  brand's settings.
- **A page of their website, or a talk they wrote, in Inputs/Material:** it backs nothing until they say it is theirs.
  Ask, then save it: `factory.py claims positions --brand <id> --add our-file --says "Inputs/Material/about.txt" --source "their website" --by "<their name>" --confirm`
- **A file that cannot be read as text** (a PDF, a Word file): say so. Ask for it as text if it matters.

An interviewer's or a guest's words are listed as someone else's. They never back a claim, even when the person
nodded along.

## 2. Save what they tell you

`factory.py claims positions --brand <id>` lists what is saved. Add one only after they said it, in their words, and
read it back first: without `--confirm` it is shown and not saved.

| They say | Save it as | Also give |
|---|---|---|
| "I'd never recommend that" | `--add no` | |
| "I don't say that any more" | `--add retired` | `--term` the exact words to catch, `--now` what they say instead |
| "We call it a gait check too" | `--add service` | `--term` each other name |
| "We don't do that" | `--add not-offered` | `--term` each name for it |
| "Only if the pain is mild, always say that" | `--add condition` | `--term` the claim's words, `--must` each wording that counts |

Every one needs `--says`, `--source` (where they said it) and `--by` (who said yes). Pick terms narrow enough that
they only catch the thing itself: a retired or not-offered term is refused wherever it stands. Once services are listed,
an offer that is not on the list is asked about, so list all of them or none.

## 3. Prepare, judge, check

1. `factory.py claims prepare --brand <id> --batch <name>` for posts, `--scripts <batch>` for scripts, `--recording
   <name>` for the text on clips and the words under them, or `--file <path>` for one text. Add `--only <id>` for one of
   them. Words already checked are skipped; `--again` includes them, for when the record has grown.
2. Read **all** of the packet it names. For every claim read AGAINST before FOR. Look for more whenever a claim could hurt
   someone if it is wrong: `factory.py claims record --brand <id> --find "ice knee"`. Try the words they would use, and
   the opposite.
3. Write one verdict per claim, in the shape at the end of the packet. When you are between two, choose the one that says
   less. "It follows from what they said" is **not on record**.
4. `factory.py claims check --brand <id> --packet <name> --verdicts <file>`. If it lists problems, nothing was recorded.
   Read the passage again before you fix a quote; do not hunt for words that happen to pass.

## 4. Tell the person

Lead with what is blocked: the line, then **their own words** and where they said them. Then what is not on record.
Then the sentences you judged to state nothing, in one line. Say what could not be read.

For each one they choose:

- **Change the draft.** Offer a version that says less or carries the condition. An edit needs a new check.
- **Let it stand.** Write down their decision and their reason, never your own:
  `factory.py claims decide --brand <id> --code <code> --by "<their name>" --why "<their reason>"`
  It is kept as their decision. It is not a pass, and those words are never used to back another draft.
- **They changed their mind.** Save the old statement as retired, with what they say now.

If the line is their own recorded sentence, show it and let them decide. **Never reword it.** Never decide for them, and
never call something passed because nothing was found: the search finds words, not meanings.

`factory.py claims log --brand <id>` shows every check and decision, with the quotes behind each.

## What it cannot do

- It finds passages by their words. The same idea in quite different words can be missed, so search again yourself.
- The lists of "no" and "only if" words are English. In another language, search for the opposite by hand.
- What is said inside a video attached to a post, and what a picture shows, are not read. Clips made here are.
- It is not legal or medical advice. The named person still signs off.
