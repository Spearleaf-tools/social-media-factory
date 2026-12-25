"""Work brought in from another system: exact words, the refresh rule, a person's decisions, the board.

    python -m unittest tests.test_earlier -v

Every brand and item here is invented.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smf import cli                                                       # noqa: E402
from smf.studio import earlier as E                                       # noqa: E402
from smf.studio.files import StudioError                                  # noqa: E402
from smf.studio.review import board as B                                  # noqa: E402
from smf.studio.review.store import Refusal                               # noqa: E402
from tests.test_board import NOW, BoardCase, needs_flask                  # noqa: E402
from tests.test_overview import snapshot                                  # noqa: E402

ODD = 'Line one\r\nLine "two"\ttab\n\n  spaced  \u2028same line\u2029 \U0001F956 crème \\ <script>x</script>'


def row(n, stage="draft", kind="script", **more):
    out = {"id": "old/%s ?#.. é" % n, "kind": kind, "title": "Loaf %s" % n, "batch": "spring", "stage": stage,
           "words": "Words for loaf %s." % n}
    out.update(more)
    return out


class EarlierCase(BoardCase):
    def file(self, rows, name="work.jsonl"):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write("".join((r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + "\n" for r in rows))
        return path

    def bring(self, rows, history=None, confirm=True):
        return E.bring_in(self.bakery, self.file(rows), self.file(history, "history.jsonl") if history else None, confirm)

    def one(self, n=1):
        return E.item(self.bakery, "old/%s ?#.. é" % n)

    def press(self, action, n=1, **kw):
        now = self.one(n)
        return E.decide(self.bakery, now["id"], now["rev"], action, **kw)


class TestClippedBefore(EarlierCase):
    def test_a_recording_clipped_elsewhere_is_not_offered_as_unfinished(self):
        folder = self.bakery.path("Inputs", "Recordings", "market day")
        os.makedirs(folder)
        with open(os.path.join(folder, "clipped-before.txt"), "w", encoding="utf-8"):
            pass
        found = [(s["key"], i["state"]) for s in B.board(self.bakery, now=NOW)["stages"] for i in s["items"] if i["title"] == "market day"]
        self.assertEqual(found, [("made", "already clipped before it was brought here")])


class TestBringingIn(EarlierCase):
    def test_a_field_that_is_not_shown_is_named_before_anything_is_written(self):
        path = self.file([row(1, picture="seat.png")])
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            E.cli_bring_in(["--brand", "maple-and-main", "--work", path])
        self.assertIn("NOT shown here: 'picture'", said.getvalue())

    def test_odd_characters_and_line_breaks_come_through_exactly(self):
        given = row(1, words=ODD, opening=ODD, notes=ODD, extra={"kept": True})
        self.bring([given])
        now = self.one()
        for key in ("words", "opening", "notes", "extra", "id"):
            self.assertEqual(now[key], given[key])
        self.assertEqual(self.press("edit", words=ODD + "\n!")["words"], ODD + "\n!")

    def test_a_preview_writes_nothing_and_the_same_file_twice_adds_nothing(self):
        before = snapshot(self.bakery.home)
        report = self.bring([row(1), row(2)], confirm=False)
        self.assertEqual((len(report["work"]["new"]), report["wrote"]), (2, False))
        self.assertEqual(snapshot(self.bakery.home), before)
        history = [{"id": "e1", "at": "2029-01-01T10:00:00Z", "what": "approve", "items": [row(1)["id"]], "who": "Sam"}]
        self.bring([row(1), row(2)], history)
        saved = snapshot(self.bakery.state_dir)
        again = self.bring([row(1), row(2)], history)
        self.assertEqual((len(again["work"]["new"]), len(again["work"]["same"]), len(again["history"]["new"])), (0, 2, 0))
        self.assertEqual(snapshot(self.bakery.state_dir), saved)

    def test_one_bad_line_refuses_both_files(self):
        good = self.file([row(1)])
        bad = [row(2), "{ nope", row(3, stage="nearly"), row(2), dict(row(4), words=None), '"text"',
               '{"id":"s","kind":"script","title":"\\ud800","batch":"","stage":"idea","words":""}']
        report = E.bring_in(self.bakery, self.file(bad, "bad.jsonl"), None, True)
        self.assertEqual([n for _f, n, _w in report["refused"]], [2, 3, 4, 5, 6, 7])
        report = E.bring_in(self.bakery, good, self.file([{"id": "e", "at": "soon", "what": "note", "items": []}], "h"), True)
        self.assertEqual([(f, n) for f, n, _w in report["refused"]], [("history", 1)])
        self.assertEqual(E.items(self.bakery), [])

    def test_a_later_file_adds_and_refreshes_but_never_touches_what_was_decided_here(self):
        self.bring([row(1), row(2), row(3), row(4)])
        self.press("edit", 2, words="My own words.")
        self.press("approve", 3)
        self.press("undo", 3)                                 # decided and taken back: not touched
        later = [row(1, words="new 1"), row(2, words="new 2"), row(3, words="new 3"), row(5)]
        report = self.bring(later)
        self.assertEqual([len(report["work"][k]) for k in ("new", "changed", "kept")], [1, 2, 1])
        self.assertEqual([self.one(n)["words"] for n in (1, 2, 3)], ["new 1", "My own words.", "new 3"])
        self.assertEqual(self.one(4)["words"], "Words for loaf 4.")          # not in the later file, still here

    def test_the_command_previews_then_brings_in(self):
        path = self.file([row(1), row(2, "posted", "post")])
        for extra, said in (([], "preview"), (["--confirm"], "Brought in")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli.main(["bring-in", "--brand", self.bakery.id, "--work", path] + extra)
            self.assertEqual(code, 0)
            self.assertIn(said, out.getvalue())
            self.assertIn("draft 1, posted 1", out.getvalue())
        self.assertEqual(len(E.items(self.bakery)), 2)


class TestDeciding(EarlierCase):
    def test_each_button_its_undo_and_a_stale_view(self):
        self.bring([row(1)])
        first = self.one()
        self.assertEqual(self.press("approve")["stage"], "approved")
        with self.assertRaises(Refusal) as caught:
            E.decide(self.bakery, first["id"], first["rev"], "approve")
        self.assertEqual(caught.exception.status, 409)
        edited = self.press("edit", words="Changed.")
        self.assertEqual((edited["stage"], edited["approved_at"]), ("draft", ""))     # the yes was to other words
        undone = self.press("undo")
        self.assertEqual((undone["stage"], undone["words"]), ("approved", "Words for loaf 1."))
        self.assertNotEqual(undone["rev"], first["rev"])
        self.assertEqual(self.press("filmed")["stage"], "recorded")
        self.press("undo")
        with self.assertRaises(Refusal):
            self.press("send_back", note="  ")
        self.assertTrue(self.press("send_back", note="Too long")["is_sent_back"])
        self.assertEqual(self.press("drop")["can"], ["undo"])
        self.assertTrue(self.press("undo")["is_sent_back"])
        lines = Path(self.bakery.state_dir, E.DECISIONS).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 8)                                                # only ever added to
        self.assertEqual(E.events(self.bakery)[0]["what"], "undo")
        self.assertEqual({e["who"] for e in E.events(self.bakery)}, {"person"})

    def test_history_is_listed_newest_first(self):
        self.bring([row(1)], [{"id": "a", "at": "2028-01-01T00:00:00Z", "what": "note", "items": [row(1)["id"]], "note": "n"},
                              {"id": "b", "at": "2029-01-01T00:00:00+01:00", "what": "filmed", "items": ["gone"]}])
        self.assertEqual([(e["what"], e["title"]) for e in E.events(self.bakery)], [("filmed", "gone"), ("note", "Loaf 1")])


class TestOnTheBoard(EarlierCase):
    def test_each_stage_lands_in_its_column(self):
        self.bring([row(n, stage) for n, stage in enumerate(E.STAGES)] + [row(9, sent_back="Too long")])
        board = self.look()
        self.assertEqual({s["key"]: sorted(i["title"] for i in s["items"]) for s in board["stages"]},
                         {"ideas": ["Loaf 0"], "making": ["Loaf 9"], "yours": ["Loaf 1"], "ready": ["Loaf 2"],
                          "made": ["Loaf 3", "Loaf 4"], "scheduled": ["Loaf 5"], "out": ["Loaf 6"]})
        self.assertIn("earlier system", board["stages"][5]["items"][0]["state"])
        self.assertEqual(self.kind(board, "script")["count"], 8)

    def test_a_damaged_file_says_could_not_read_and_is_never_empty(self):
        self.bring([row(1)])
        for name in (E.WORK, E.DECISIONS):
            path = Path(self.bakery.state_dir, name)
            was = path.read_bytes() if path.exists() else None
            path.write_bytes(b"{ broken")
            with self.assertRaises(StudioError):
                E.items(self.bakery)
            self.assertIn("could not be read", self.kind(self.look(), "script")["could_not_read"][0])
            with self.assertRaises(StudioError):
                self.bring([row(2)])
            self.assertEqual(path.read_bytes(), b"{ broken")
            path.write_bytes(was) if was is not None else path.unlink()

    def test_700_items_load_in_under_2_seconds(self):
        self.bring([row(n, E.STAGES[n % 7], words=ODD * 20) for n in range(700)])
        self.press("approve", 1)
        started = time.time()
        board = B.board(self.bakery, now=NOW)
        self.assertLess(time.time() - started, 2)
        self.assertEqual(sum(len(s["items"]) for s in board["stages"]), 700)

    @needs_flask
    def test_the_page_reads_and_presses_through_the_server(self):
        from smf.studio.review.server import create_app
        self.bring([row(1, words=ODD)])
        web = create_app(self.bakery, [], board=True).test_client()
        web.environ_base["HTTP_ORIGIN"] = "http://localhost"     # a browser says which page a change comes from
        ident = row(1)["id"]
        got = web.get("/api/board/earlier", query_string={"id": ident}).get_json()["item"]
        self.assertEqual((got["words"], got["where"], got["film"]), (ODD, "draft", None))
        ok = web.post("/api/board/earlier", json={"id": ident, "rev": got["rev"], "action": "approve"}).get_json()["item"]
        self.assertEqual((ok["where"], ok["film"]["words"]), ("validated", ODD))
        stale = web.post("/api/board/earlier", json={"id": ident, "rev": got["rev"], "action": "drop"})
        self.assertEqual((stale.status_code, stale.get_json()["item"]["rev"]), (409, ok["rev"]))
        self.assertEqual(web.get("/api/board/earlier?id=nothing").status_code, 404)
        self.assertEqual(web.post("/api/board/earlier", data="x", content_type="text/plain").status_code, 415)
        self.assertEqual(web.post("/api/board/earlier", json={}, headers={"Origin": "https://elsewhere.example"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
