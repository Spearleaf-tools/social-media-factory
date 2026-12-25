"""links.py - a link to the brand's own website says which post it was in.

    tag_post(brand, post)                     called once, where a post is made; returns what to tell the person
    tag_words(brand, words, platform, id)     the same for one piece of text (a long video's description)
    untagged(words)                           the words without the Factory's tags, for every check and comparison
    tags_on(post)                             the utm_content values a post's links carry, for matching results

A tag is the usual four values at the end of the address:
    ?utm_source=linkedin&utm_medium=social&utm_campaign=social-posts&utm_content=<the post's id>
The campaign never changes, so no batch or client name ends up in public and the Factory can always tell its
own tags from a person's.

WHICH LINKS: full addresses (http:// or https://) on the website in the brand's settings, and its subdomains. If
that setting names one page of a shared site, only links under that page. A link that already has any utm_ value
is the person's own and is left exactly as it is, unless the tag is the Factory's from an older post.
WHICH PLACES: the caption, thread and first comment only on networks where a reader can tap a link there
(TAPPABLE). Elsewhere a tag is only clutter. The separate link field is always tagged: nobody reads it as prose.
TOO LONG: words that would pass the network's limit with tags in them are left without.
SWITCH OFF: `accounts.tag_website_links: false` in the brand's settings. On when it is not set.
"""
from __future__ import annotations

import re
from urllib.parse import unquote_plus, urlsplit

from smf.studio.lint import PLATFORM_CHAR_LIMITS, length_on

# Not Instagram or TikTok (a link in a caption or comment is plain text), nor Pinterest and Google Business
# (their link is a separate field). YouTube only for long videos: links under Shorts cannot be tapped.
TAPPABLE = ("facebook", "linkedin", "twitter", "threads", "bluesky", "youtube")
SOURCE = {"twitter": "x", "gmb": "google-business"}
_OURS = re.compile(r"([?&])utm_source=[a-z0-9-]+&utm_medium=social&utm_campaign=social-posts&utm_content=[a-z0-9-]+")
_URL = re.compile(r"https?://[^\s<>\"]+", re.IGNORECASE)
_ANY_TAG = re.compile(r"[?&]utm_[a-z]+=", re.IGNORECASE)
_CONTENT = re.compile(r"[?&]utm_content=([^&#\s<>\")]+)", re.IGNORECASE)


def is_on(brand):
    return (brand.data.get("accounts") or {}).get("tag_website_links") is not False


def _split(address):
    try:
        parts = urlsplit(address)
        host = (parts.hostname or "").lower()
    except ValueError:
        return "", ""
    return (host[4:] if host.startswith("www.") else host), parts.path.rstrip("/")


def website(brand):
    """(host without www, path) of the brand's own website, or ("", "") when none is set."""
    raw = str((brand.data.get("business") or {}).get("website") or "").strip()
    host, path = _split(raw if "://" in raw else "https://" + raw)
    return (host, path) if re.fullmatch(r"[a-z0-9.-]+\.[a-z0-9-]{2,}", host) else ("", "")


def _is_own(address, site):
    host, path = _split(address)
    own_host, own_path = site
    if not own_host:
        return False
    if own_path:                                        # one page of a site that may hold other people's pages too
        return host == own_host and (path == own_path or path.startswith(own_path + "/"))
    return host == own_host or host.endswith("." + own_host)


def untagged(words):
    return _OURS.sub("", words or "")


def _tagged(words, site, source, content):
    tag = "utm_source=%s&utm_medium=social&utm_campaign=social-posts&utm_content=%s" % (source, content)

    def one(m):
        found = m.group(0)
        address = found.rstrip(".,;:!?'*]}\u2019\u201d\u2026")
        while address.endswith(")") and address.count(")") > address.count("("):
            address = address[:-1].rstrip(".,;:!?'*]}\u2019\u201d\u2026")
        # Letters outside plain ASCII: where the address ends is a guess, and a wrong guess breaks the link.
        if not address.isascii() or _ANY_TAG.search(address) or not _is_own(address, site):
            return found
        base, mark, fragment = address.partition("#")
        joiner = "" if base.endswith(("?", "&")) else "&" if "?" in base else "?"
        return base + joiner + tag + mark + fragment + found[len(address):]

    return _URL.sub(one, words)


def tag_words(brand, words, platform, content_id, tappable=True):
    """(the words, did they become too long to tag). A Factory tag from an older post is always replaced or removed."""
    bare = untagged(words)
    if not (tappable and is_on(brand)):
        return bare, False
    content = re.sub(r"[^a-z0-9]+", "-", str(content_id).lower()).strip("-")
    out = _tagged(bare, website(brand), SOURCE.get(platform, platform), content)
    if out != bare and length_on(platform, out) > PLATFORM_CHAR_LIMITS.get(platform, float("inf")):
        return bare, True
    return out, False


def _in_words(post):
    return post.platform in TAPPABLE and (post.platform != "youtube" or post.media_type == "video")


def tag_comment(brand, post, words):
    """(a first comment as it goes under this post, was it too long to tag)."""
    from smf.studio.posts import FIRST_COMMENT_MAX      # posts reads this module too, so it is imported when used
    out, too_long = tag_words(brand, words, post.platform, post.id, _in_words(post))
    if len(out) > FIRST_COMMENT_MAX.get(post.platform, len(out)) and out != untagged(words):
        return untagged(words), True
    return out, too_long


def tag_post(brand, post):
    """Tag a post that was just made, before anyone sees it. Never touches one that was approved."""
    if post.approved_at:
        return []
    in_words = _in_words(post)
    too_long = []

    def tag(words, what, tappable=in_words):
        words, long_ = tag_words(brand, words, post.platform, post.id, tappable)
        too_long.extend([what] if long_ else [])
        return words

    post.text = tag(post.text, "the caption")
    post.thread = [tag(seg, "tweet %d" % i) for i, seg in enumerate(post.thread, start=2)]
    post.first_comment, long_ = tag_comment(brand, post, post.first_comment)
    too_long.extend(["the first comment"] if long_ else [])
    post.link = tag(post.link, "the link", True)
    notes = ["The link in %s was left without a tag, because the words would pass the network's limit with it. Visits "
             "from that link cannot be counted for this post." % what for what in too_long]
    if any(untagged(w) != w for w in [post.text, post.first_comment, post.link] + post.thread):
        notes.insert(0, "Links to %s's website in this post now say which post they came from, so visits can be counted."
                     % brand.name)
    return notes


def tags_on(post):
    words = [post.text, post.first_comment, post.link] + list(post.thread)
    return {unquote_plus(t) for w in words for t in _CONTENT.findall(w or "")}
