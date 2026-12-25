# The full edit: a talking clip designed from its first frame to its last

> Craft, so it carries no research date. Every example is invented. `words-to-pictures.md` finds the picture for an
> idea and `motion-clips.md` says how a graphic moves. This page is what a whole edited clip needs on top.

A brand gets a full edit when its settings say `"video": {"edit": {"style": "full"}}`. Its numbers live there and its
own page about its videos is named there as `rulebook`; both are printed in every contract, and the check holds a
design to them. Any other brand's clips are **trimmed, not edited**: say so when you show them.

## Before you draw: is the clip worth editing?

A graphic cannot save a clip that starts wrong. Fix these in the cut list, never with a picture.

- **It never starts mid-thought.** The first words make sense to somebody who has seen nothing else.
- **The opening leaves something open**, and the clip answers it: "Your loaf is not broken" makes people ask what is.
- **The last line is worth sending to someone**, and runs back into the first when the clip plays again.

## Design it as one piece

1. **Say the one thing it says**, in a sentence. That is `idea`.
2. **Find the picture only this clip could have.** That is `signature`. It is planted early, changes in the middle and
   pays off near the end: the dough that will not rise, the kitchen going cold, the same dough lifting its cloth.
3. **Give every other beat its own picture**, from the words said in it. Mix the ways of showing things.
4. **Never bring a picture over from another clip.** Two clips that look alike read as one template.

## Its shape

| Part | What happens |
|---|---|
| Frame one | The title, whole, with the first picture already moving |
| The middle | A new picture with each new thought. Switch between `screen`, `rect` and `split`, and between light and dark boards |
| One or two moments | The speaker alone, for the reassurance and the point, with a close-up on the words that matter |
| The end | The speaker alone. No banner, no request over the last line |

## Words

- The captions rest while a graphic with words is up, so **its words are the captions**. Carry the sentence: "their
  sourdough starter", not "starter".
- Each word lands as it is said, never after. A late last word is refused, because nobody could read it: let it arrive
  a tenth of a second sooner, or with the word before it.
- Only words the speaker says.

## Movement

- **Before the word, the picture waits, but it is never still.** It breathes, looks round, sways. Then it changes on
  the word.
- Small things pop in; big things slide or grow. A slow push in keeps a long picture alive.
- Two movements on one thing need two boxes, one inside the other. On the same box the second replaces the first.
- A cue is already a time, such as `1.2s`. Write `animation-delay:var(--clock)` or `calc(var(--clock) + .1s)`. Multiply
  it by anything and the browser ignores the line, so everything arrives at once.

## Where things go

- `screen`: the words at the top of the stage, the drawing in the middle of the whole frame.
- `rect`: the drawing above the window, about 350 pixels high. It may touch the window: things can land on it or run
  round it.
- `split`: the drawing above `--window-top`.

## Sound

Effects on new sections and on the signature moment, as many as the brand's settings say. Quiet music under all of it,
from the brand's own licensed tracks or the starter tracks it said yes to. The voice is never changed when the brand
says `"voice": "as recorded"`.

## Look before you show it

Make the preview and look at one frame for every second. Is any picture parked? Is anything over the words? Would
somebody watching without sound follow it? Fix, then ask the person. They approve; you never do.
