"""imagegen.py - an image made for a brand by OpenAI's image model, with the person's own key.

    plan = imagegen.plan("a warm loaf on a floured board, morning light", shape="tall")
    print(plan["text"])                      # the price and the exact request, before anything
    rel = imagegen.generate(brand, plan["prompt"], shape="tall", confirm=True)

THREE RULES, enforced here so no skill can forget them
  1. The cost is said first, and so is the request. `plan()` gives both, and spends nothing.
  2. Nothing is spent without a yes. `generate()` refuses unless it is called with
     confirm=True, and the refusal carries the plan so it can be shown. Every try is a new
     charge, so every try needs its own yes.
  3. A key is never shown. It travels in a header, and every message is scrubbed of it.

What the person asks for is what is requested: a scene, an object, a texture, a person. The
image is saved in the brand's own folder (Brand/brand-kit/photos/generated/) with a record of
the request, the model, the date and what it cost, so it is never mistaken for a photograph the
brand took. `spent()` adds those records up.

The request text leaves this computer and goes to OpenAI. Nothing else about the brand is sent,
with one exception: `reference`, one photo the picture has to look like. Only a caller that has
checked the brand may use that photo this way passes one (smf/youtube/presenter.py: the presenter,
with their recorded yes). A smaller copy is sent, without the photo's hidden details (place, camera).

PRICES are OpenAI's own per-image figures for the model below, read from its model page on the
date given. Reading a reference photo costs extra, and OpenAI does not say beforehand how much, so
the plan gives a careful estimate and the record keeps what the answer says was used. Only a model with a price in this table can be used, so the cost can always be
said first. When OpenAI changes its prices or its models, this table is the one place to update.
"""
from __future__ import annotations

import base64
import io
import json
import os
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from smf import keys
from smf.brands import BrandError
from smf.studio.render import library

ENDPOINT = "https://api.openai.com/v1/images/generations"
EDIT_ENDPOINT = "https://api.openai.com/v1/images/edits"          # the same service, given a photo to work from
KEY_NAME = "OPENAI_API_KEY"
DEFAULT_MODEL = "gpt-image-2.6-sunburst"
PRICES_CHECKED = "2026-12-23"
PRICES_SOURCE = "https://developers.openai.com/api/docs/guides/image-generation"
SHAPES = {"square": "1024x1024", "tall": "1024x1536", "wide": "1536x1024"}
QUALITIES = ("low", "medium", "high")
PRICES_USD = {                     # model -> quality -> size -> dollars for one image
    "gpt-image-2.6-sunburst": {
        "low": {"1024x1024": 0.0247, "1024x1536": 0.0199, "1536x1024": 0.0199},
        "medium": {"1024x1024": 0.0435, "1024x1536": 0.034, "1536x1024": 0.034},
        "high": {"1024x1024": 0.0527, "1024x1536": 0.0412, "1536x1024": 0.0412},
    },
}
TOKEN_USD = {"text_in": 5e-6, "image_in": 8e-6, "out": 30e-6}      # the model's published rates, per token
# OpenAI publishes no count for a photo sent to this model. The last count it did publish, for an
# earlier model reading a photo closely, comes to about 5 cents at today's rate.
REFERENCE_ESTIMATE_USD = 0.055
REFERENCE_SIDE = 1024              # longest side of the copy that is sent, in pixels
MAX_PROMPT = 4000
TIMEOUT_SECS = 240


class ImageError(BrandError):
    """An image could not be made. The message is for the person, and never holds a key."""


class NotConfirmed(ImageError):
    """generate() was called without confirm=True. Carries the plan so it can be shown."""

    def __init__(self, plan):
        ask = "Say yes to go ahead." if keys.has(KEY_NAME) else (
            "There is no OpenAI key yet, so it cannot be made: add a line %s=<your key> to the keys file yourself "
            "(never paste a key into the chat). A drawn design needs no key." % KEY_NAME)
        ImageError.__init__(self, "Nothing was made and nothing was spent. %s %s" % (plan["text"], ask))
        self.plan = plan


def _money(amount):
    cents = amount * 100.0
    return "about %s cent%s" % (("%.1f" % cents).rstrip("0").rstrip("."), "" if cents == 1 else "s") \
        if amount < 1 else "about $%.2f" % amount


def plan(prompt, shape="tall", quality="medium", model=DEFAULT_MODEL, reference=None):
    """What one try would ask for and what it would cost. Spends nothing and sends nothing."""
    text = " ".join(str(prompt or "").split())
    if not text:
        raise ImageError("Say what the image should show.")
    if len(text) > MAX_PROMPT:
        raise ImageError("That description is very long (over %d characters). Shorten it." % MAX_PROMPT)
    if shape not in SHAPES:
        raise ImageError("'%s' is not a shape. Choose: %s." % (shape, ", ".join(SHAPES)))
    if quality not in QUALITIES:
        raise ImageError("'%s' is not a quality. Choose: %s." % (quality, ", ".join(QUALITIES)))
    if model not in PRICES_USD:
        raise ImageError("The price of '%s' is not recorded here, so its cost could not be said first. Models "
                         "with a recorded price: %s." % (model, ", ".join(PRICES_USD)))
    size = SHAPES[shape]
    price = PRICES_USD[model][quality][size]
    says = "One %s image at %s quality costs %s on your OpenAI account (OpenAI's price as of %s). " % (
        shape, quality, _money(price), PRICES_CHECKED)
    if reference:
        price = round(price + REFERENCE_ESTIMATE_USD, 4)
        says += ("Reading the photo costs extra. OpenAI does not say beforehand how much, so allow %s in all: that is an "
                 "estimate, not a quote. The photo '%s' would be sent to OpenAI. " % (_money(price), Path(reference).name))
    return {"prompt": text, "shape": shape, "size": size, "quality": quality, "model": model, "price_usd": price,
            "text": says + "This is what would be sent to OpenAI: \"%s\"." % text}


def spent(brand):
    """(how many generated images this brand has, what they cost in dollars), from their records."""
    count, total = 0, 0.0
    for row in library.list_images(brand):
        if row["source"] == "generated":
            record = library.read_record(Path(brand.home) / row["image"])
            count += 1
            total += float(record.get("cost_usd") or 0)
    return count, round(total, 4)


def _scrub(text, key):
    text = keys.redact(str(text))
    return text.replace(key, "[%s hidden]" % KEY_NAME) if key and len(key) >= 6 else text


def _explain(status, body, key):
    message = ""
    try:
        message = str((json.loads(body).get("error") or {}).get("message") or "")
    except (ValueError, AttributeError):
        pass
    message = _scrub(message, key)[:300]
    if status == 401:
        return "OpenAI did not accept the key. Open the keys file, paste the OpenAI key again on one line, save, and try again."
    if status == 429:
        return ("OpenAI says the account is out of credit or is being used too fast. Check the billing page of the "
                "OpenAI account, then try again. (%s)" % message if message else
                "OpenAI says the account is out of credit or is being used too fast. Check its billing page.")
    if status == 400:
        return "OpenAI turned this request down: %s Change the description and try again." % (message or "no reason given.")
    return "OpenAI could not make the image just now (error %s). %s" % (status, message or "Try again in a minute.")


def _small_copy(path):
    """A PNG copy of a photo, turned the right way up, without its hidden details, small enough to send."""
    from PIL import Image, ImageOps
    try:
        with Image.open(str(path)) as im:
            seen = ImageOps.exif_transpose(im).convert("RGBA")
    except (OSError, ValueError):
        raise ImageError("The photo '%s' could not be opened. Nothing was sent or spent." % Path(path).name)
    copy = Image.new("RGB", seen.size, (255, 255, 255))      # a cut-out goes on white; a new picture carries no details
    copy.paste(seen, mask=seen.getchannel("A"))
    copy.thumbnail((REFERENCE_SIDE, REFERENCE_SIDE))
    out = io.BytesIO()
    copy.save(out, "PNG")
    return out.getvalue()


def _form(fields, picture):
    """(body, content type) for a request that carries one picture, as OpenAI's edit road expects it."""
    mark = "smf-" + uuid.uuid4().hex
    body = b"".join(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (mark, k, v)).encode("utf-8")
                    for k, v in fields.items())
    body += ('--%s\r\nContent-Disposition: form-data; name="image[]"; filename="reference.png"\r\n'
             'Content-Type: image/png\r\n\r\n' % mark).encode("utf-8") + picture
    return body + ("\r\n--%s--\r\n" % mark).encode("utf-8"), "multipart/form-data; boundary=" + mark


def _used(answer, estimate):
    """What a try with a photo really cost, from the counts in the answer; the estimate when it gives none."""
    try:
        use = answer["usage"]
        given = use["input_tokens_details"]
        return round(given["image_tokens"] * TOKEN_USD["image_in"] + given["text_tokens"] * TOKEN_USD["text_in"]
                     + use["output_tokens"] * TOKEN_USD["out"], 4)
    except (KeyError, TypeError):
        return estimate


def generate(brand, prompt, name=None, shape="tall", quality="medium", model=DEFAULT_MODEL, shows_person=None,
             confirm=False, opener=None, reference=None, extra=None):
    """Make one image and save it in the brand's folder. Returns its path relative to the brand's
    folder (use it in a design as brand:<that path>). Raises NotConfirmed, carrying the plan,
    unless confirm is True."""
    todo = plan(prompt, shape, quality, model, reference)
    if confirm is not True:                                  # rule 2: nothing is spent without a yes
        raise NotConfirmed(todo)
    keys.load()
    key = os.environ.get(KEY_NAME, "").strip()
    if not key:
        raise ImageError("There is no OpenAI key yet, so nothing was made or spent. Making images uses your own "
                         "OpenAI account (%s for one like this). Add a line %s=<your key> to the keys file "
                         "yourself; never paste a key into the chat." % (_money(todo["price_usd"]), KEY_NAME))
    asked = {"model": todo["model"], "prompt": todo["prompt"], "size": todo["size"], "quality": todo["quality"], "n": 1}
    if reference:
        body, kind = _form(asked, _small_copy(reference))
    else:
        body, kind = json.dumps(asked).encode("utf-8"), "application/json"
    request = urllib.request.Request(EDIT_ENDPOINT if reference else ENDPOINT, data=body, method="POST",
                                     headers={"Authorization": "Bearer " + key, "Content-Type": kind})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=TIMEOUT_SECS) as response:
            answer = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ImageError(_explain(e.code, e.read().decode("utf-8", "replace"), key))
    except (urllib.error.URLError, OSError, ValueError):
        raise ImageError("OpenAI could not be reached, or its answer could not be read. It is not certain whether "
                         "this try was charged; check the usage page of the OpenAI account before trying again.")
    try:
        picture = base64.b64decode(answer["data"][0]["b64_json"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise ImageError("OpenAI answered without an image. This try may have been charged; check the usage page "
                         "of the OpenAI account before trying again.")
    with tempfile.TemporaryDirectory(prefix="smf-image-") as tmp:
        scratch = Path(tmp) / "image.png"
        scratch.write_bytes(picture)
        try:
            from PIL import Image
            with Image.open(str(scratch)) as im:
                im.verify()
        except Exception:
            raise ImageError("OpenAI sent something that is not a picture. This try may have been charged; check "
                             "the usage page of the OpenAI account.")
        return library.file_image(
            brand, scratch, "generated", where_from=todo["prompt"], licence="Made for this brand with its own OpenAI account",
            shows_person=shows_person, name=name or todo["prompt"][:40],
            extra={"model": todo["model"], "quality": todo["quality"], "size": todo["size"],
                   "cost_usd": _used(answer, todo["price_usd"]) if reference else todo["price_usd"], **(extra or {})})
