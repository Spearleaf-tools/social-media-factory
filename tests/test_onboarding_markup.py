"""Words from a website, a draft or a person are only ever words on the onboarding page: never page code.

Every value the page draws is given markup with a handler in it, in every shape the answers can take. The page must
come out with exactly the elements and attributes harmless words give. The server refuses it wherever only known
values fit.

    python -m unittest tests.test_onboarding_markup -v
"""
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from smf import brands
from smf.onboarding_page import session as S, summary
from tests import test_onboarding_rev13 as rev13
from tests.test_onboarding import BrandCase, needs_flask
from tests.test_onboarding_plain_ending import YES, everything, run_page

HOSTILE = "zq'\"><img src=x onerror=alert(1)><b title='"
HARMLESS = "zq harmless"
REPORTED = "<img src=x onerror=alert(1)>"          # the exact shape the review of the page used
SCHEMA = S._schema()["properties"]["answers"]["properties"]


class Tags(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.found, self.styles, self.words = [], [], ""
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.found.append((tag, tuple(name for name, _ in attrs)))
        self.styles += [value for name, value in attrs if name == "style"]

    def handle_data(self, data):
        self.words += data


def custom(**suggestions):
    return dict(YES, status="unconfirmed", source="draft", id="custom", suggestions=suggestions)


def suggested(word, platforms=None, colour=None):
    """Everything the assistant may suggest from a description, with `word` in every place."""
    return {"suggestions": dict({k: [word] for k in ("myths", "mistakes", "rules")}, audience_who=word, audience_way=word,
                                platforms=platforms or [word]),
            "topic_ideas": {k: [word] for k in ("audience_questions", "objections", "steps")},
            "palettes": [{k: colour or word for k in ("background", "text", "accent")}],
            "font_pair": {"heading": word, "body": word}, "video_ideas": [word], "compliance_candidate": word}


def filled(schema, word, status="confirmed", flag=False, strict=False):
    """An answer with every part filled: `word` in every text part (only the free ones when `strict`)."""
    kind = schema.get("type")
    if kind == "object":
        parts = schema.get("properties")
        if not parts:
            return {word: [word]}
        return {k: status if k == "status" and status in v["enum"] else filled(v, word, status, flag, strict) for k, v in parts.items()}
    if kind == "array":
        return [filled(schema.get("items") or {"type": "string"}, word, status, flag, strict)]
    if kind == "boolean":
        return flag
    if kind in ("integer", "number"):
        return max(1, schema.get("minimum", 1))
    if "enum" in schema:
        return schema["enum"][0]
    if strict and "pattern" in schema:
        return "#1B4D3E" if "#" in schema["pattern"] else "custom"
    return word


def text_parts(schema, path=()):
    """(path, rule) for every text part of an answer; a path step is a name, or 0 for a list's first item."""
    if schema.get("type") == "object":
        for name, sub in (schema.get("properties") or {}).items():
            yield from text_parts(sub, path + (name,))
    elif schema.get("type") == "array":
        yield from text_parts(schema.get("items") or {"type": "string"}, path + (0,))
    elif schema.get("type") == "string":
        yield path, schema


def put(value, path, word):
    for step in path[:-1]:
        value = value[step]
    value[path[-1]] = word


def everything_with(word, status, flag):
    fields = [f["id"] for f in S.fields()["core"] + S.fields()["deep"] + (S.fields().get("extra") or [])]
    a = {k: filled(v, word, status, flag) for k, v in SCHEMA.items()}
    a["starter_pack"] = custom(**suggested(word))
    a["provenance"] = {f: {"origin": "document", "generator": word, "refs": [word], "status": status} for f in fields}
    a["inventory"]["fields"] = {f: {"coverage": "partly", "refs": [word], "missing": word} for f in fields}
    a["identities"][0].update(id=word, remove=False)
    a["platforms"]["by_speaker"] = {word: ["instagram"]}
    intake = dict(S.blank_intake(), answers=a, followups={f: word for f in fields})
    box = {"alternatives": [{"cid": word, "answer": x} for x in (word, {"value": word, "refs": [word]})]}
    intake["candidates"] = {k: box for k in SCHEMA if k not in S.GROUP_KEYS}
    return intake


# Every question, and every panel that opens under one, as the page writes them. The panels are stand-ins that keep
# what is written to them.
DRAW = """
  try {
  const V2 = window.V2, F = V2.fields(), out = {};
  const fields = [].concat(F.core, F.deep, F.extra || []), button = { setAttribute() {}, parentNode: {} };
  const panel = (id) => (EL[id] = { hidden: true, innerHTML: "", getAttribute() { return null; }, setAttribute() {}, addEventListener() {},
                                    querySelector() { return {}; }, querySelectorAll() { return []; } });
  fields.forEach((f) => {
    out[f.id] = V2.fieldHTML(f);
    ["suggest", "ideas"].forEach((what) => { const p = panel("f-" + f.id + "-suggest"); V2.act(f, what, button); out[f.id + " " + what] = p.innerHTML; });
  });
  V2.act(V2.fieldById("rules"), "compliance", button); out.compliance = button.parentNode.innerHTML;
  if (V2.inventory()) { out.found = V2.foundHTML(); }
  ["packLineHTML", "packPickerHTML", "firstScreenHTML", "settingsHTML", "closingHTML", "neededLeftHTML"].forEach((n) => { out[n] = String(V2[n]()); });
  fields.forEach((f) => { out[f.id + " chip"] = V2.chip(f) + (V2.coverageTag(f) || ""); });
  process.stdout.write(JSON.stringify(out) + "\\n", () => process.exit(0));      // all of it, before leaving
  } catch (e) { done("the page stopped: " + e.stack); }
"""


def drawn(case, intake, body=DRAW):
    packs = json.dumps(dict(S.starter_packs(), packs=[]))
    with mock.patch.object(rev13, "ORDER_HARNESS", rev13.ORDER_HARNESS.replace("{ packs: [] }", packs)):
        out = run_page(case, intake, body)
    case.assertFalse(str(out).startswith("the page stopped"), out)
    return out


@needs_flask
class TestThePageDrawsWordsAsWords(unittest.TestCase):
    maxDiff = None

    def same_page(self, hostile, harmless):
        self.assertEqual(set(hostile), set(harmless))
        for name, html in hostile.items():
            seen = Tags(html)
            self.assertEqual(seen.found, Tags(harmless[name]).found, name)
            self.assertFalse([a for _, attrs in seen.found for a in attrs if a.startswith("on")], name)
        return "".join(hostile.values())

    def test_every_answer_in_every_state(self):
        for status in ("confirmed", "unconfirmed"):
            for flag in (False, True):
                with self.subTest(status=status, flag=flag):
                    page = self.same_page(*(drawn(self, everything_with(w, status, flag)) for w in (HOSTILE, HARMLESS)))
                    self.assertGreater(page.count("&lt;img src=x"), 40)              # it really was on the page

    def only(self, field, body=None, **answers):
        intake = dict(S.blank_intake(), answers=answers)
        return drawn(self, intake, body or 'done(window.V2.fieldHTML(window.V2.fieldById("%s")));' % field)

    def panel(self, **answers):
        return self.only("goal_platforms", DRAW, **answers)["goal_platforms suggest"]

    def test_a_suggested_platform(self):
        seen = Tags(self.panel(starter_pack=custom(**suggested("zq", platforms=[REPORTED]))))
        self.assertIn(REPORTED, seen.words)                                             # shown as text
        self.assertNotIn("img", [tag for tag, _ in seen.found])

    def test_the_six_platforms_still_show_their_names(self):
        seen = Tags(self.panel(starter_pack=custom(**suggested("zq", platforms=list(brands.PLATFORMS)))))
        self.assertIn("LinkedIn, Instagram, Facebook, TikTok, YouTube, X", seen.words)

    def test_a_speakers_id_kind_and_name(self):
        for part in ("id", "kind", "name"):
            person = dict(YES, id="sam", kind="person", name="Sam", **{})
            person[part] = HOSTILE
            tame = dict(person, **{part: "other" if part == "kind" else "sam"})
            for field in ("identities", "goal_platforms", "filming"):
                hostile, harmless = (Tags(self.only(field, identities=[p])) for p in (person, tame))
                self.assertEqual(hostile.found, harmless.found, (part, field))

    def test_a_brand_name_is_spelled_out_as_text(self):
        seen = Tags(self.only("name", name=dict(YES, value="A&b <i>")))
        self.assertIn("Spelled: A-&-B  <-I->", seen.words)

    def test_a_colour_or_a_font_cannot_bring_its_own_styles(self):
        bad = "red;position:fixed"
        for colour, shown in ((bad, "background:none"), ("#1B4D3E", "background:#1B4D3E")):
            seen = Tags(self.only("colours", starter_pack=custom(**suggested("zq", colour=colour))))
            self.assertEqual(seen.styles.count(shown), 3)
        for font, shown in (("x';position:fixed;y:'", "x;position:fixed;y:"), ("Trebuchet MS", "Trebuchet MS"), ("x\\", "x")):
            seen = Tags(self.only("colours", fonts=dict(YES, heading=font)))
            self.assertIn("font-family:'%s'" % shown, seen.styles)


class TestTheServerRefusesIt(BrandCase):
    def pack(self, platforms):
        return custom(suggestions={"platforms": platforms})

    def test_the_reported_platform_is_refused_everywhere_it_could_arrive(self):
        self.assertTrue(S.validate_answer("starter_pack", self.pack([REPORTED])))
        self.assertTrue(S.validate_answer("starter_pack", self.pack(REPORTED)))
        self.assertTrue(S.validate_answer("platform_candidates", [dict(YES, platform=REPORTED)]))
        for answers in ({"starter_pack": self.pack([REPORTED])}, {"platform_candidates": [{"platform": REPORTED}]}):
            with self.assertRaises(S.SessionError) as refused:
                S.intake_from_draft({"answers": answers})
            self.assertNotIn("<img", str(refused.exception))

    @needs_flask
    def test_the_page_cannot_save_it(self):
        from smf.onboarding_page import server
        session = self.start()
        before = Path(session["intake"]).read_bytes()
        r = server.create_app(session["code"]).test_client().post(
            "/%s/api/answer" % session["code"], json={"key": "starter_pack", "answer": self.pack([REPORTED])},
            headers={"Host": "127.0.0.1:8652"})
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("<img", r.get_data(as_text=True))
        self.assertEqual(Path(session["intake"]).read_bytes(), before)

    def test_every_real_platform_and_every_bundled_suggestion_passes(self):
        self.assertEqual(S.validate_answer("starter_pack", self.pack(list(brands.PLATFORMS))), [])
        for name in brands.PLATFORMS:
            self.assertEqual(S.validate_answer("platform_candidates", [dict(YES, platform=name)]), [], name)
        for pack in S.starter_packs()["packs"]:
            given = {k: pack[k] for k in ("suggestions", "topic_ideas", "palettes", "font_pair", "video_ideas")}
            self.assertEqual(S.validate_answer("starter_pack", custom(**given)), [], pack["id"])

    def test_every_text_part_is_refused_or_drawn_as_words(self):
        """The table: markup in each text part of each answer in turn. A part with a list of allowed values or a set
        shape refuses it. Any other part takes words, and the page test above hands every one of those to the page."""
        refused, words = 0, 0
        for key, schema in SCHEMA.items():
            sound = filled(schema, "zq", strict=True)
            known = S.validate_answer(key, sound)
            for path, rule in text_parts(schema):
                answer = json.loads(json.dumps(sound))
                put(answer, path, HOSTILE)
                new = [p for p in S.validate_answer(key, answer) if p not in known]
                self.assertNotIn(HOSTILE, " ".join(new))
                if "enum" in rule or "pattern" in rule:
                    self.assertTrue(new, "%s %s let markup in" % (key, path))
                    refused += 1
                else:
                    drawn_with = everything_with(HOSTILE, "confirmed", False)["answers"][key]
                    if key != "starter_pack":                                        # its own shape: suggested()
                        for step in path:
                            drawn_with = drawn_with[step]
                        self.assertEqual(drawn_with, HOSTILE, "%s %s is not on the page test's page" % (key, path))
                    words += 1
        self.assertGreater(refused, 200)
        self.assertGreater(words, 100)

    def test_answers_saved_before_the_check_still_open_without_it(self):
        old = {"starter_pack": custom(suggestions={"platforms": ["instagram", "Threads", REPORTED], "myths": ["Keep me"]},
                                      palettes=[{"background": "red", "text": "#111111", "accent": "#222222"}]),
               "platform_candidates": [dict(YES, platform="X"), dict(YES, platform="tiktok")],
               "name": dict(YES, value="Second Stride")}
        session = self.start()
        S.write_json(session["intake"], dict(S.blank_intake(), answers=old))
        intake = S.load_intake(session)
        self.assertEqual(S.validate_intake(intake), [])
        given = intake["answers"]["starter_pack"]["suggestions"]
        self.assertEqual(given, {"suggestions": {"platforms": ["instagram"], "myths": ["Keep me"]}, "palettes": []})
        self.assertEqual([c["platform"] for c in intake["answers"]["platform_candidates"]], ["tiktok"])
        self.assertEqual(intake["answers"]["name"], old["name"])
        brand, _ = self.build_brand()
        path = S.brand_answers_path(brand)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        S.write_json(path, dict(S.blank_intake(brand.id), answers=old))
        self.assertEqual(S.validate_intake(S.reopen_intake(brand)), [])


class TestTheSummaryDrawsWordsAsWords(BrandCase):
    def page(self, word):
        def words_in(value, schema):
            if schema.get("type") == "object" and isinstance(value, dict):
                return {k: words_in(v, (schema.get("properties") or {}).get(k, {})) for k, v in value.items()}
            if schema.get("type") == "array" and isinstance(value, list):
                return [words_in(v, schema.get("items") or {}) for v in value]
            free = schema.get("type") == "string" and "enum" not in schema and "pattern" not in schema
            return word if free else value
        answers = {k: words_in(v, SCHEMA[k]) for k, v in everything().items()}
        answers["name"] = dict(everything()["name"], value="Zq %d" % len(word))      # its folder's name comes from this
        brand, _ = self.build_brand(answers)
        brand = brands.Brand(brand.id, brand.home, dict(brand.data, name=word))
        return Path(summary.build(brand)).read_text(encoding="utf-8")

    def test_hostile_answers_give_the_same_page_as_harmless_ones(self):
        hostile = self.page(HOSTILE)
        self.assertIn("&lt;img src=x", hostile)
        self.assertFalse(re.search(r"<img src=x", hostile))
        self.assertEqual([t for t in Tags(hostile).found if t[0] != "br"],
                         [t for t in Tags(self.page(HARMLESS)).found if t[0] != "br"])


if __name__ == "__main__":
    unittest.main()
