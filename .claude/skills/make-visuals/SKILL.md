---
name: make-visuals
description: Make a brand's pictures for social posts, in its own colours and name. Use when the person says "make a carousel", "make visuals for these posts", "I need an image for this", "make a stat card", "turn this post into a carousel", "make a LinkedIn PDF", or after write-posts when posts need pictures (Instagram always does). Draws a picture made for one post's own idea, plus carousels, stat cards, before-and-after cards, alert and headline cards, note cards, post-style cards and bold text cards on this computer, with no key and no photos needed. Also use for "make it look like...", "in the style of...", "change our style", "animate this", "make it move", "an animated graphic".
---

# Make visuals

The Factory draws pictures on this computer, in the brand's colours, with its name stamped on
them. No account, no key, no internet. You write a small description of each picture (a
**spec**); the renderer draws it and makes sure the text fits.

## First: is there an idea to show?

Read the post and ask what it says that a person could **see**.

- **There is one** ("cold dough is slow dough", "the lid keeps the steam in"): draw it as a **free
  design**, made for this one post. This is the first choice. Go to "Free design" below.
- **The words or a number really are the picture** (a real figure, a list to save, steps, a line
  worth quoting): use a fixed kind from the table.

A set of fixed cards with new words in them is a formula, and followers stop seeing it. Do not
reach for a card because it is quicker.

## What it can draw

| Kind | Use it when |
|---|---|
| `carousel` | Teaching something in steps. Cover, 2 to 8 middle slides, a closing slide. Best for saves. Add `"pdf": true` for a LinkedIn document |
| `stat` | One number carries the point. The number needs a source |
| `split` | A before and an after |
| `alert` | A warning or a mistake to avoid |
| `headline` | One strong claim |
| `notes` | A short list that should feel jotted down |
| `post-screenshot` | A thought that reads like a post. Shows the identity's initials unless the brand has supplied its own photo |
| `bold-text` | One line, big. Layout `ad` or `statement` |
| `free` | **The first choice when the post holds an idea that can be shown.** You draw the picture yourself, in any style the person asks for, still or moving; see "Free design" below |

`playbooks/visual-formats.md` explains when each works and why the look should rotate. The plan
for the week names a kind for each post (`visual_format.draws_as` lists the fixed formats that
fit). Keep a planned carousel, stat card or photo. Where it names a plain word card and the post
holds an idea you can show, draw the idea and tell the person in one sentence. Never use the
same look twice running.

The eight fixed kinds are drawn without photos. A brand's own photos can be attached to a post
as they are (`posts attach`). A **free design** can hold pictures: the brand's own photos, stock
photos, and images generated with the person's own OpenAI key. See "Pictures inside a free
design" below.

**The person decides what goes in their pictures.** If they ask for a stock photo of a person,
or a generated person, make it. The only time you do not is when they have told you this brand
does not want generated people. What does not change is rule 2 on the **words**: a stock or
generated person is never captioned as a named customer, and no quote or result is put beside
them unless it is real.

## How to make one

**1. Write the spec** as a JSON file in `.factory/tmp/`. The full field list for every format is
at the top of `smf/studio/render/__init__.py`; read it the first time. The essentials:

```json
{
  "format": "carousel",
  "identity": "person",
  "name": "why-sourdough-is-dense",
  "slides": [
    {"headline": "Why your sourdough is dense", "accent": "dense", "kicker": "One cause. One fix."},
    {"kind": "point", "headline": "Your dough is not late. It is cold.", "accent": "cold"},
    {"kind": "checklist", "title": "Ready when", "items": ["It has grown by half", "It wobbles like set custard"]},
    {"kind": "cta", "headline": "Save this for Saturday", "accent": "Saturday"}
  ]
}
```

**2. The words on a picture follow the same rules as the post.** They come from the post and
the brand's material. Nothing invented. A `stat` slide or card, and a free design slide, take a
`"source"` for their number (`fact:<id>`). The other kinds refuse that setting: their numbers are
traced to the brand's facts as they are. A number that does not trace is still drawn, but the report
flags it as unverified and you must tell the person. Keep the brand's never-mention names and banned words off pictures too: run the text
through the same check as a caption if you are unsure.

**3. Pictures are not captions.** One idea per slide. A headline is a line, not a paragraph. If
the renderer says a line is too long, **shorten the words**; do not fight the layout. It names
the slide and the line.

**4. Draw it.**
`factory.py visuals --brand <id> --spec <file>` (add `--check` to validate without drawing).
Pictures land in the brand's Output folder under visuals, in slide order, with a report beside
them (what was shrunk to fit, any number without a source). A brand that posts only to TikTok
gets tall pictures (9:16) unless the spec names a size; tall pictures keep their words clear of
the app's own buttons and caption. A dark brand keeps its dark look on every slide; asking for
`"ground": "bold"` by name still gets the headline colour as the background.

**5. Look at what you made.** Open the phone-size overview first: the command prints where it
is (a `phone-size` folder beside the pictures, never one of the pictures). That is the size
people meet it. Is the headline the biggest thing, does each slide make sense alone, does
anything look cramped? Then open any picture that looks wrong at full size. Fix the spec and draw
again. Then show the person, starting with the overview.

Read the **words file** beside the pictures too (its name ends in `-words.txt`). It lists every
line of words on every picture with the source it was given, and under any number what the fact
check found. A line marked "no source given" was checked against nothing, so be sure it is
something the brand really says.

**6. Attach them to the post.**
`factory.py posts attach --brand <id> --batch <batch> --id <post id> --media <files in order>`
**After a redraw, always add `--replace`** and name every picture the post should have. Without it the new
picture goes after the old one, which stays the picture the feed shows. When they sent a post back for a new
picture, this is also what puts it on the review page again for their yes.
Changing the pictures on a post that was already approved cancels the approval, by design.

**Pictures in a batch must differ.** When you attach, the Factory compares the first picture of
the post (the one the feed shows) with the first picture of every other post in the batch for the
same identity and platform, and with that account's earlier batches. A carousel's own slides are
never compared with each other, and the same picture on two platforms is fine. It answers in
three ways:

- **Not saved.** Two posts would show almost the same picture. Change the design or the format of
  one and draw it again. Never change the person's words just to get a picture through; if the
  two posts really say the same thing, tell the person.
- **A note.** Two pictures share a layout and colours, the same fixed format runs back to back,
  or a picture repeats one from an earlier batch. Change it, or tell the person in one sentence
  and let them keep it on purpose.
- **Not compared.** A file could not be opened, or an earlier batch could not be read. Nothing was
  checked there, so look at those pictures side by side yourself.

When the batch has all its pictures, run `factory.py posts check --brand <id> --batch <batch>`.
It repeats the comparison for the whole batch and also says when one fixed format, one way of
showing an idea or one look is on more than about a third of an account's posts. If it says so,
redraw one of them another way. A free design with no plan cannot be counted, and it says that too.

## Free design

The eight kinds above are fixed layouts: every brand gets the same shapes in its own colours.
A **free design** has no layout. You design the picture for this brand and this post, and the
Factory draws it and checks it.

**Ask once per set, with a default.** Once you have found the pictures (step 1), say in a sentence
what you will draw and why ("the dough waiting at a snowy bus stop, because the post says it is
cold, not late"). "Yes" is a complete answer. Do not ask picture by picture. If the person wants the same look as before,
read the last design back: every free design is saved beside its pictures as
`<name>-design.json`.

**1. Find the picture, in words, before drawing anything.** Read `playbooks/words-to-pictures.md`.
Say the post's idea in one sentence. Then sketch **two or three different pictures**, each using a
different way from that file, one line each: what is seen, where, and what is happening. Pick the
one that would still make the point with its words covered and could not be moved onto another
post. Run `factory.py visuals --brand <id> --looks` first, so you know which ways and looks the
last designs used. Keep the sketches to yourself unless the person wants to choose.

**2. Write the plan into the spec**, beside `"slides"`:

```json
"plan": {
  "idea": "Cold dough is slow dough, so a long wait is not a mistake.",
  "way": "borrowed-scene",
  "look": "scene",
  "setting": "a bus stop at night in the snow, the dough waiting in a hat and scarf",
  "style": "soft and quiet, like a children's picture book"
}
```

**Style, in their own words.** `style` is optional free text, never a menu.
- **They did not ask for one:** leave it out. The brand's own style is used and written into the design
  for you. `--looks` prints it first: read it and draw from it without asking again. If the brand has none,
  start from its colours, fonts and the looks it likes.
- **They asked for something different this time:** write their words in `style`. It is for this set
  only; the brand's own style is not touched.
- Either way, turn the words into the seven choices in the playbook ("Any style": palette, type, line,
  light, texture, spacing, movement) before drawing. If they name a film, an artist or a company, write
  its general qualities instead, and copy nothing of theirs.

`way` and `look` use the names in the playbook. A carousel made of free pictures has one plan for
the set. When you reuse an old design or a saved look, write a new plan for the new post: the old
one describes the old picture.

**3. Draw it as an illustration, not as a layout.** Give the thing itself most of the picture. Build
it from many simple shapes: light on one side, a shadow under it, the small details that make it
that thing and no other (the cuts on a loaf, crumbs on the shelf). Keep lines and dots off the
words. Never copy the drawing from an earlier design and change the words.

**4. Look at it with the words covered.** The command prints a second overview with every word
hidden. Open it and say in one sentence what the picture shows, as if you had never read the post.
If that sentence is not the idea in the plan, or the picture could belong to any post, the point is
lost: redraw it, or go back to your second sketch. Then open the finished picture at full size and
look for accidents: a shape that reads as a face, a line through a word, something that should
touch and does not. Then read the style line the command prints and judge the picture against those
words: would a stranger name that style? The Factory cannot see style, so this check is yours. Expect
to redraw at least once.

**Writing the page.** `"format": "free"`, and each slide has `html` (what goes inside the picture)
and `css` (its styling). The full contract is at the top of `smf/studio/render/free.py`; read it
the first time. In short:

- Fonts are `smf-display`, `smf-body`, `smf-mono` and `smf-poster`. No other font can load.
- The brand's colours arrive as `var(--ground)`, `var(--ink)`, `var(--accent)` and so on. Start
  from them and vary which one leads. Use a colour outside the brand's own only when the person
  asks for it or agrees to it.
- No scripts, no links, no web addresses. Type, colour, boxes, SVG shapes, and pictures
  from the brand's own photos folder (next section). For paper grain, wobbly ink or soft light, use an
  SVG `<filter>`. For many of one thing (snow, windows, a crowd), draw it once and repeat it with
  `<use href="#name">` or `<pattern>`; a page holds at most 20,000 characters of each kind.
- Leave off small extras (labels, page dots, a footer line, the brand's name) unless the person
  asks for them. Fewer words, bigger.
- A number still needs `"source"` on its slide, pointing at the brand's fact (`fact:<id>`).

**What the Factory checks on the drawn picture.** Every word is on the picture and not cut off,
is at least 24 pixels on a 1080-wide picture, is in one of the four fonts, and can be read
against what is really behind it. Names the brand never mentions and words it has banned stop
the picture. Numbers are read from the picture itself and traced to the brand's facts. If a
check fails, nothing is saved and the message names the picture and the words.

**A free design is a picture, not a word card.** The Factory also looks at each free picture with
its words hidden. If almost nothing is left, it still draws it and adds a note: that is words on
a background, which a fixed kind already does well. Put the idea in the picture (draw the thing
itself, or use a photo), or use the fixed kind.

**Fixing a failure.** Change the size, the spacing or the layout. **Never change the person's
words to make a picture pass**; if only shorter words would fit, say so and ask. After two failed
tries, stop: tell them in a sentence or two what would not fit, and offer the nearest fixed kind.

**Look before you show.** Full size, phone size and words hidden, every picture. Then show the
person. If they do not like it, ask what to change and redraw with the
same words.

## Make it move

Any free design can also be a short silent film, for a Reel, a Short, a Story or a moving post. Offer it when the
idea is a change (rising, cooling, filling, breaking). Read "When it moves" in the playbook first.

1. Draw the finished picture first, and get it right as a still.
2. Add CSS `@keyframes` that lead **up to** that picture, and `"seconds": 6` (3 to 15) on the slide. Use
   `"size": "story"` for Reels, Shorts and TikTok; portrait and square work too. Write
   `animation: rise 2s ease-out .5s both`, so each piece waits in its first position and stays in its last.
3. Draw it as usual. You get the still and an MP4 of the same name. The still is the film's last frame.
   Allow from ten seconds to a few minutes: rain, blur and grain over the whole picture are the slow ones. Putting each moving
   piece in its own `<svg>` with `will-change: transform`, and the filter inside it, is much quicker.
4. Open the six-frame strip the command names. Does the change tell the idea with the words covered?
   Is the first frame worth stopping for? Then show the person the film itself.

It is refused, and nothing is saved, when nothing moves, when words move or are covered while they should be
read, when words shown earlier are gone by the end, when something flashes fast, or when the file is not
right for phones. Fix the design, not the words. It needs the video tools
(`factory.py setup --tier video`); without them the still can be drawn now. Attach the MP4 to a post like
any picture: its words are checked the same way.

## Pictures inside a free design

A design names a picture from the brand's folder with `brand:` in front:
`<img src="brand:Brand/brand-kit/photos/loaf.jpg">`, or `url(brand:...)` in the styling.
`factory.py visuals --brand <id> --images` lists what the brand has and where each came from.
Three sources:

**Their own photos.** They drop files into the photos folder inside their brand kit. Free.

**Stock photos.** Free. Give them a ready search link on Unsplash or Pexels (or another free
site they prefer) for what the picture needs, ask them to download the one they like, then file
it for them:
`factory.py visuals --brand <id> --add-image "<the downloaded file>" --source stock --from "<the photo's page>" --licence "<one sentence>" --shows-person yes`
Say the licence in one sentence when you file it. Unsplash: free to use, including for business,
no credit needed; it cannot be resold as it is. Pexels: free to use, no credit needed; do not
show an identifiable person in a bad light, and do not suggest the people or brands in the photo
endorse the product. Those two were read on 9 October 2026; for any other site, read its licence
page first and tell the person what it says.

**Generated images.** The main route for most people: realistic, and made to order. It uses the
person's own OpenAI key and costs them money per image, so:

1. `factory.py visuals --brand <id> --generate "<what it should show>"` (add `--shape tall`,
   `square` or `wide`, and `--quality low`, `medium` or `high`). This **spends nothing**. It
   prints the price and the exact words that would be sent to OpenAI. Read both to the person.
2. Only after they say yes, run the same command again with `--confirm`. Add `--shows-person yes`
   or `no`, and `--image-name` for a short name.
3. Show them the image **on its own** before putting it on a picture. Every other try is
   another charge and needs another yes; `--images` shows the running total.

If there is no OpenAI key, the command says so. They add `OPENAI_API_KEY=<their key>` to the
keys file themselves. Never ask for the key in the chat.

**Be straight about what a picture is.** When a stock or generated picture shows something the
brand sells, say plainly that it is not their product and ask before using it. The render report
lists every stock or generated picture used, and adds a note when one that may show a person
sits beside a claim or a quote; read those notes to the person. Words that are part of a
generated image cannot be checked by the Factory, so read them yourself.

## Keeping a look

When the person is happy with a set, ask once: **"Do you want to keep this as a template going
forward?"** If yes:
`factory.py visuals --brand <id> --save-look "<their name for it>" --design <the design file beside the pictures> --about "<one line>"`

Before designing, run `factory.py visuals --brand <id> --looks`. It lists the brand's saved
looks and its three most recent free designs with their pictures. Open those pictures. If the
person asks for a saved look, start from its design, write the new words into it and draw it;
every check runs again. If your new design would repeat the layout and colour treatment of the
recent ones and they did not ask for the same, change it or say so in one sentence. The same
look every time is how followers stop seeing a brand's posts.

## The brand's own style

Every brand has its own style, and it gets sharper over time. It is one sentence or a few, in the
person's words, kept in the brand's settings and used for every new free design of that brand only.

When they like a picture, or correct one ("less busy", "I love the paper feel"), say in one sentence what you
would remember, and ask: **"Shall I make that part of your style from now on?"** Only after a yes, write
the whole improved style (the old words with the new part worked in, at most 600 characters, nothing
they did not say or agree to) to a small file and save it:

```json
{"visual": {"picture_style": "Warm cut paper with visible grain. Few things, big. Never glossy."}}
```

`factory.py update-brand --brand <id> --answers <that file>`

No answer, or "just this once", means it is not saved. If a correction goes against the saved style, ask
which one they mean. Ask at most once per set, together with the question about keeping the look: a look
keeps one whole design to reuse; the style is what every new design starts from.

## Making them for a whole batch

Go post by post. For the posts with an idea to show, write all the plans first and read them side
by side: a different way and a different look for each neighbour, and the words not always in the
same place. For the rest, vary the fixed kinds down the batch (polished, then native-looking, then
raw) the way the plan laid it out. For each Instagram post, a picture is required. For LinkedIn, one real
picture is the usual choice for a person with under about 20,000 followers; a carousel saved as a PDF suits bigger
accounts, company pages and anything worth saving.

## Showing a new brand what it looks like

`factory.py visuals --brand <id> --demo` draws one of every kind with obviously fake sample
words, in their colours. Use it at the end of onboarding, and whenever they change their colours.

## If the look is wrong

Colours, the name stamp, the footer line and fonts come from the brand's settings, never from
the spec. Change them with **onboard-brand** ("change my colours"), which updates the settings
and re-syncs. A brand can drop its own font files into its brand kit's fonts folder and name
them in its settings; otherwise the bundled open-licence fonts are used. Nothing is ever fetched
from the internet while drawing.
