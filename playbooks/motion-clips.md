# Motion clips rulebook: designed graphics over a talking clip

> Craft, so it carries no research date. Every example is invented. Finding the picture for an idea is in
> `words-to-pictures.md`; read that first. A brand whose clips are edited from end to end also needs `full-edit.md`,
> and where the two differ that page wins. This page holds only what movement and a voice add.

## What a graphic is for

The speaker carries the clip. A graphic earns its place when the viewer understands something faster by
seeing it: a change, a size, an order, a cause. If the caption already says it, leave the face on screen.

**Cover the words.** If the picture then says nothing, it is a card repeating the caption. Design it again.

## The moments to choose

- Three to six graphics suit a clip of 30 to 45 seconds. Fewer is fine. Boards count as one.
- **Bring the face back** for the reassurance, the point and the ask. People trust a person, not a diagram.
- One graphic, one idea. "Cold dough is slow dough" is a graphic. The recipe is not.
- A graphic over the first second replaces the opening card only if it carries the card's own words.

## Movement

- **Show the first state as the idea begins, and change it on the word.** The clock is already on the wall when
  she says "watch the dough"; it fades on "not the clock".
- **One object that keeps changing** beats a new picture each time. The same loaf rises, stalls, then rises again.
- Let the change finish on its word, then rest. The Factory refuses words that do not stay long enough to read.
- Move the drawing, not only the words. Words sliding in over a still picture is decoration.
- Nothing flashes, and nothing loops for its own sake.

## Words on screen

Eight at most, and fewer is better. Use words the speaker says. Anything else, "Before" for example, is listed
for the person to agree to. A drawn amount is a claim: twelve loaves on a shelf says twelve.

## Sound

None by default. One soft effect can mark the word where the meaning changes: `"sound": {"clock": "paper"}` puts it
on that cue, by the effect's name or its kind (`factory.py sounds` lists them). At least 4 seconds apart. A riser
ends on the cue; every other effect starts there. `sound.md` says when to leave it out, which is most of the time.

## Which layout

| Layout | Good for |
|---|---|
| `screen` | A picture that needs the whole frame. The voice carries on |
| `split` | The speaker and the graphic together: a comparison while she reacts to it. Draw above `--window-top` only |
| `over` | One small thing beside the speaker. Words go above the head or below the chin, on a solid panel |

A ranking or a tier list is a board, not a design: write the rows and the Factory draws it.

## Writing the page

Each graphic is one 1080 by 1920 page: `html`, `css` and CSS animations, no scripts. It is given:

- `--stage-left`, `--stage-top`, `--stage-right`, `--stage-bottom`: every word stays inside. Place things by
  these and not by fixed numbers, because a disclaimer or a face makes the room smaller.
- each cue by its name. With `"cues": {"clock": "clock"}`, `var(--clock)` is when its word is said, as a time (`1.2s`).
- the brand's fonts and colours, as in any free design.

Finish a change on its word by starting it a little early:

    .clock { animation: fade .3s linear calc(var(--clock) - .3s) both }
    @keyframes fade { to { opacity: .15 } }

Paint the whole frame for `screen`, and everything above `--window-top` for `split`. For `over`, leave the
background empty.

## What it costs

These are **estimates, not measurements**. Designing one clip may take your AI 25,000 to 45,000 tokens, so three
clips is a large piece of work on a small plan. Every version of a clip shares the same graphics, so more versions
cost no more design. Drawing takes a minute or so per clip on an ordinary computer.

So: offer the three clips the person likes best, look at the one picture sheet instead of frame by frame, redraw
once, then ask.
