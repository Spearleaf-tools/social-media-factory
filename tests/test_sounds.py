"""Tests for the starter music and effects, and a brand's own sounds beside them.

    python -m unittest tests.test_sounds -v

What is proved here: every shipped sound is listed with its licence and checksum and is as loud as it
says; a bed runs round its loop without a jump; a brand that was never asked gets no music; a brand
with its own music never hears the starter beds; a person's file is refused without a source, a
licence and a yes, and is copied, never changed. The sounds used are made here; no recording is kept.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import unittest
from pathlib import Path

from smf import brands
from smf.video import common, montage, sounds
from smf.video import variants as V
from smf.video.common import VideoError
from tests import test_variants as TVV
from tests import test_video as TV

ROOT = Path(__file__).resolve().parent.parent
LIBRARY = Path(sounds.LIBRARY)
SAID = {"source": "Recorded in the shop by Ava", "licence": "Our own", "may_use": True}


class TestTheStarterLibrary(unittest.TestCase):
    def test_the_list_and_the_files_agree_and_every_sound_says_what_it_is(self):
        rows = sounds.starter()
        on_disk = {p.relative_to(LIBRARY).as_posix() for p in LIBRARY.rglob("*") if p.suffix in sounds.AUDIO_FILES}
        self.assertEqual({r["file"] for r in rows}, on_disk)
        self.assertEqual(len({r["name"] for r in rows}), len(rows))
        for r in rows:
            self.assertIn(r["kind"], ("music",) + sounds.EFFECT_KINDS)
            self.assertTrue(r["mood"] and r["source"] and r["licence"] and r["seconds"] > 0, r)
        self.assertEqual(len(sounds.starter("music")), 6)
        self.assertLess(sum((LIBRARY / f).stat().st_size for f in on_disk), 8 * 1024 * 1024)

    def test_every_file_is_in_the_binaries_list_with_its_checksum(self):
        lock = json.loads((ROOT / "smf" / "BINARIES.lock").read_text(encoding="utf-8"))["binaries"]
        for r in sounds.starter():
            entry = lock["smf/video/sound_library/" + r["file"]]
            self.assertEqual(entry["sha256"], hashlib.sha256(Path(r["path"]).read_bytes()).hexdigest(), r["name"])

    def test_only_our_own_sounds_and_the_public_domain_pack_ship(self):
        for r in sounds.starter():
            self.assertTrue(r["source"].startswith(("made for the Factory", "Kenney, Interface Sounds")), r)
            self.assertEqual("CC0" in r["licence"], r["source"].startswith("Kenney"), r)

    def test_the_settings_know_exactly_the_beds_there_are(self):
        schema = json.loads((ROOT / "smf" / "brand.schema.json").read_text(encoding="utf-8"))
        allowed = schema["properties"]["video"]["properties"]["starter_music"]["items"]["enum"]
        self.assertEqual(allowed, [r["name"] for r in sounds.starter("music")])


@unittest.skipUnless(TV.HAS_VIDEO, TV.NEEDS_VIDEO)
class TestHowTheySound(unittest.TestCase):
    def samples(self, path, *before):
        import numpy as np
        ff, _fp = common.programs()
        done = subprocess.run([ff, "-v", "error"] + list(before) + ["-i", path, "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
                              capture_output=True)
        return np.frombuffer(done.stdout, "<f4")

    def test_every_bed_is_level_unclipped_and_never_silent(self):
        import numpy as np
        for r in sounds.starter("music"):
            with self.subTest(bed=r["name"]):
                loud, peak = sounds.loudness(r["path"])
                self.assertAlmostEqual(loud, sounds.MUSIC_LUFS, delta=0.5)
                self.assertLess(peak, sounds.MUSIC_PEAK)
                self.assertTrue(60 <= r["seconds"] <= 90)
                sound = self.samples(r["path"])
                seconds = sound[:len(sound) // 48000 * 48000].reshape(-1, 48000)
                self.assertGreater(np.sqrt((seconds ** 2).mean(axis=1)).min(), 0.01)

    def test_a_bed_goes_round_without_a_gap_or_a_jump(self):
        import numpy as np
        for r in sounds.starter("music"):
            with self.subTest(bed=r["name"]):
                once, twice = self.samples(r["path"]), self.samples(r["path"], "-stream_loop", "1")
                n = len(once)
                self.assertEqual(len(twice), 2 * n)
                self.assertAlmostEqual(n / 48000.0, r["seconds"], delta=0.06)      # an mp3 lists its padding too
                steps = np.abs(np.diff(twice))
                self.assertLessEqual(steps[n - 5:n + 5].max(), np.abs(np.diff(once)).max())
                quiet = np.sqrt((twice[n - 480:n + 480] ** 2).mean())
                self.assertGreater(quiet, 0.005)                    # the music carries on across the join

    def test_every_effect_peaks_where_it_should_and_starts_and_ends_at_nothing(self):
        for r in sounds.starter():
            if r["kind"] != "music":
                sound = self.samples(r["path"])
                self.assertAlmostEqual(abs(sound).max(), 10 ** (sounds.EFFECT_PEAK / 20), delta=0.01, msg=r["name"])
                self.assertLess(max(abs(sound[0]), abs(sound[-1])), 0.01, r["name"])

    def test_the_effects_can_be_made_again_from_the_code(self):
        import numpy as np
        from smf.video.sound_library import make_sounds
        for name in make_sounds.EFFECTS:
            shipped = self.samples(str(LIBRARY / "effects" / (name + ".wav")))
            again = make_sounds.make_effect(name)
            self.assertEqual(len(again), len(shipped), name)
            self.assertLess(np.abs(again - shipped).max(), 0.001, name)


class TestWhichMusicAClipGets(TVV.VariantCase):
    def ask_for(self, **video):
        self.bakery = brands.update("maple-and-main", {"video": video})
        return [v["recipe"] for c in self.plan(n=6)["clips"] for v in c["versions"] if v["recipe"]["music"]]

    def own_track(self, name="Ava's loop.mp3", *folder):
        path = Path(self.bakery.path(*(folder or ("Brand", "music")), name))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"a stand-in")
        return path

    def test_a_brand_that_was_never_asked_or_said_no_gets_none(self):
        self.assertNotIn("starter_music", brands.blank_master("x", "X")["video"])
        self.assertEqual(self.ask_for(), [])
        self.assertIn("Nobody has asked", sounds._music_line(self.bakery))
        self.assertEqual(self.ask_for(starter_music=[]), [])
        self.assertIn("as this brand chose", sounds._music_line(self.bakery))

    def test_a_brand_that_said_yes_gets_only_the_beds_it_named(self):
        recipes = self.ask_for(starter_music=["calm", "hopeful"])
        self.assertTrue(recipes)
        self.assertLessEqual({r["music_bed"] for r in recipes}, {"starter/calm", "starter/hopeful"})
        self.assertEqual(V.resolve_bed(self.bakery, dict(recipes[0], music_bed="starter/calm")), sounds.starter_bed("calm"))
        self.assertEqual(V.resolve_bed(self.bakery, dict(recipes[0], music_bed="starter/serious")), "")
        with self.assertRaises(brands.BrandError):
            brands.update("maple-and-main", {"video": {"starter_music": ["polka"]}})

    def test_the_brands_own_music_is_used_alone(self):
        self.own_track()
        recipes = self.ask_for(starter_music=["calm"], music_folder="Brand/music")
        self.assertEqual({r["music_bed"] for r in recipes}, {"Brand/music/Ava's loop.mp3"})

    def test_an_empty_folder_falls_back_to_the_starter_beds_but_a_wrong_one_does_not(self):
        os.makedirs(self.bakery.path("Brand", "music"))
        self.assertEqual({r["music_bed"] for r in self.ask_for(starter_music=["calm"], music_folder="Brand/music")}, {"starter/calm"})
        self.assertEqual(self.ask_for(music_folder="Brand/not there"), [])
        self.assertIn("could not be found", V.music_beds(self.bakery)[1])

    def test_the_brands_own_effects_are_never_played_as_music(self):
        self.own_track("ding.wav", *sounds.OWN_EFFECTS)
        self.own_track("loop.mp3", *sounds.OWN_MUSIC)
        self.ask_for(music_folder="Brand")
        self.assertEqual([os.path.basename(b) for b in V.music_beds(self.bakery)[0]], ["loop.mp3"])


@unittest.skipUnless(TV.HAS_VIDEO, TV.NEEDS_VIDEO)
class TestAddingASound(TV.VideoCase):
    def make(self, name, sound="sine=frequency=330:duration=4", gain="-15dB"):
        path = os.path.join(self.tmp.name, name)
        ff, _fp = common.programs()
        subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", sound, "-af", "volume=" + gain, path], check=True)
        return path

    def run_verb(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sounds.cli_sounds(list(args))
        return code, out.getvalue()

    def test_a_track_is_copied_levelled_noted_and_turned_on_and_the_original_is_untouched(self):
        track = self.make("Ava's caf\u00e9 loop.wav")
        before = Path(track).read_bytes()
        code, said = self.run_verb("add", "--brand", "maple-and-main", "--file", track, "--source", SAID["source"],
                                   "--licence", SAID["licence"], "--may-use", "--mood", "warm")
        self.assertEqual(code, 0, said)
        self.assertEqual(Path(track).read_bytes(), before)
        brand = brands.load("maple-and-main")
        beds, note = V.music_beds(brand)
        self.assertEqual((len(beds), note), (1, ""))
        self.assertAlmostEqual(sounds.loudness(beds[0])[0], sounds.MUSIC_LUFS, delta=0.5)
        row = sounds.notes(brand)[0]
        self.assertEqual((row["source"], row["licence"], row["mood"]), (SAID["source"], SAID["licence"], ["warm"]))
        self.assertIn("own music (1 track)", said)
        code, said = self.run_verb("--brand", "maple-and-main")
        self.assertEqual(code, 0)
        self.assertIn(row["name"], said)
        self.assertIn("light-drive", said)

    def test_it_is_refused_without_a_source_a_licence_or_a_yes(self):
        track = self.make("loop.wav")
        before = sorted(Path(self.bakery.home).rglob("*"))
        for missing in ({"source": " "}, {"licence": ""}, {"may_use": False}):
            with self.assertRaises(VideoError):
                sounds.add(self.bakery, track, **dict(SAID, **missing))
        for bad in (os.path.join(self.tmp.name, "nothing.wav"), self.make("silent.wav", "anullsrc=duration=2")):
            with self.assertRaises(VideoError):
                sounds.add(self.bakery, bad, **SAID)
        self.assertEqual(sorted(Path(self.bakery.home).rglob("*")), before)

    def test_the_same_name_twice_never_overwrites(self):
        track = self.make("loop.wav")
        first = sounds.add(self.bakery, track, **SAID)
        second = sounds.add(brands.load("maple-and-main"), track, **SAID)
        self.assertEqual((first["name"], second["name"]), ("loop", "loop-2"))
        self.assertEqual(len(sounds.notes(self.bakery)), 2)

    def test_a_track_already_in_the_music_folder_is_noted_as_it_stands(self):
        folder = self.bakery.path("Brand", "music")
        os.makedirs(folder)
        inside = os.path.join(folder, "Old loop.wav")
        os.replace(self.make("old.wav"), inside)
        before = Path(inside).read_bytes()
        brand = brands.update("maple-and-main", {"video": {"music_folder": "Brand/music"}})
        self.assertIn("NO NOTE", self.run_verb("list", "--brand", "maple-and-main")[1])
        sounds.add(brand, inside, **SAID)
        self.assertEqual((os.listdir(folder), Path(inside).read_bytes()), (["Old loop.wav"], before))
        self.assertNotIn("NO NOTE", self.run_verb("list", "--brand", "maple-and-main")[1])

    def test_an_effect_goes_beside_the_music_and_turns_nothing_on(self):
        row = sounds.add(self.bakery, self.make("ding.wav", "sine=frequency=900:duration=0.2"), kind="pop", **SAID)
        self.assertEqual(row["file"], "Brand/sounds/effects/ding.wav")
        self.assertAlmostEqual(sounds.loudness(os.path.join(self.bakery.home, row["file"]))[1], sounds.EFFECT_PEAK, delta=0.5)
        self.assertEqual(V.music_beds(brands.load("maple-and-main")), ([], ""))


@unittest.skipUnless(TV.HAS_VIDEO, TV.NEEDS_VIDEO)
class TestAFilmWithAStarterBed(TV.VideoCase):
    def film(self, bed):
        home = montage.film_dir(self.bakery, "Spring")
        os.makedirs(home, exist_ok=True)
        ff, _fp = common.programs()
        subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:duration=6",
                        "-pix_fmt", "yuv420p", os.path.join(home, "oven.mp4")], check=True)
        subprocess.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=sample_rate=48000:duration=5",
                        os.path.join(home, "read.wav")], check=True)
        common.write_json_atomic(os.path.join(home, montage.PLAN_FILE), {
            "title": "Spring", "size": [320, 180], "fps": 25, "gap": 0.0, "voice": {"recording": "read.wav"},
            "sources": {"oven": {"file": "oven.mp4", "credit": "Test pattern"}}, "music": {"bed": bed, "level_db": -12},
            "lines": [{"say": "Fresh bread.", "from": 0.0, "to": 4.0, "shots": [{"source": "oven", "at": 1.0}]}]})
        return home

    def test_the_bed_is_heard_and_an_unknown_name_is_refused_by_the_check(self):
        home = self.film("calm")
        montage.render(self.bakery, "Spring", say=lambda *_: None)
        self.assertGreater(sounds.loudness(os.path.join(home, montage.FILM_FILE))[0], -40)      # the voice is silent here
        self.assertEqual(montage.make_music(self.bakery, "Spring")["mode"], "bed")
        self.film("polka")
        errors = " ".join(montage.check(self.bakery, "Spring")["errors"])
        self.assertIn("no starter bed called 'polka'", errors)
        self.assertIn("light-drive", errors)


@unittest.skipUnless(TV.HAS_VIDEO, TV.NEEDS_VIDEO)
class TestAClipWithAStarterBed(TVV.RealClipsCase):
    def test_the_finished_version_is_made_with_it(self):
        self.bakery = brands.update("maple-and-main", {"video": {"starter_music": ["calm"]}})
        self.plan(clip_ids=["B1"], n=V.MAX_VERSIONS)
        result = V.render_variants(self.bakery, TVV.REC)
        self.assertEqual(result["failed"], [])
        used = [e["applied"]["music"] for e in V.load_log(self.bakery, TVV.REC) if e["applied"]["music"]]
        self.assertTrue(used)
        self.assertEqual({m["bed"] for m in used}, {"calm.mp3"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
