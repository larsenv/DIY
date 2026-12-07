"""Smoke tests for the converters. Run from the repo root:  python -m unittest discover tests"""

import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mido
from PIL import Image

from diytools import bmp4mio, midi2mio, miolib, png2mio, web


def make_midi(bars=4, bpm=120):
    """A C major scale on one channel plus a kick/snare/hat drum line."""
    mid = mido.MidiFile(ticks_per_beat=480)
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm)))
    track.append(mido.Message("program_change", channel=0, program=0))
    scale = [60, 62, 64, 65, 67, 69, 71, 72]
    for i in range(bars * 8):
        track.append(mido.Message("note_on", channel=0, note=scale[i % 8], velocity=90, time=0))
        track.append(mido.Message("note_off", channel=0, note=scale[i % 8], velocity=0, time=240))
    drums = mido.MidiTrack()
    mid.tracks.append(drums)
    for i in range(bars * 8):
        drums.append(mido.Message("note_on", channel=9, note=(36, 42, 38, 42)[i % 4], velocity=100, time=0))
        drums.append(mido.Message("note_off", channel=9, note=(36, 42, 38, 42)[i % 4], velocity=0, time=240))
    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


def png_bytes(size, color, mode="RGBA"):
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, format="PNG")
    return buf.getvalue()


def checksums_ok(mio):
    return miolib.fix_checksums(mio) == mio


class MidiTests(unittest.TestCase):
    def test_converts_to_valid_record(self):
        res = midi2mio.convert(make_midi(), "scale.mid")
        self.assertEqual(len(res.mio), 8192)
        self.assertEqual(res.bpm, 120)
        self.assertEqual(res.blocks, 2)  # 4 bars = 2 blocks of 2 bars
        self.assertTrue(checksums_ok(res.mio))
        self.assertTrue(res.drums)

    def test_long_song_is_split(self):
        data = make_midi(bars=100)
        first = midi2mio.convert(data, "long.mid", 0)
        self.assertGreater(first.parts, 1)
        last = midi2mio.convert(data, "long.mid", first.parts - 1)
        self.assertEqual(last.part, first.parts - 1)

    def test_garbage_is_rejected(self):
        with self.assertRaises(Exception):
            midi2mio.convert(b"not a midi file", "x.mid")

    def test_half_steps_round_up(self):
        # banker's rounding used to send 0.5 to step 0 and 1.5 to step 2
        self.assertEqual([midi2mio.quantise(t, 2, False) for t in (1, 3, 5)], [1, 2, 3])


class ImageTests(unittest.TestCase):
    def test_cel_has_requested_size_and_palette(self):
        out = bmp4mio.convert(png_bytes((100, 50), (228, 49, 34, 255)), 32, 32)
        img = Image.open(io.BytesIO(out))
        self.assertEqual(img.size, (32, 16))  # aspect ratio kept
        allowed = {tuple(int(c[i : i + 2], 16) for i in (1, 3, 5)) for c in bmp4mio.HEX_COLORS}
        allowed.add(bmp4mio.TRANSPARENT)
        self.assertLessEqual(set(img.convert("RGB").getdata()), allowed)

    def test_small_image_is_scaled_up(self):
        out = bmp4mio.convert(png_bytes((8, 8), (248, 248, 115, 255)), 16, 16)
        self.assertEqual(Image.open(io.BytesIO(out)).size, (16, 16))

    def test_background_is_exact(self):
        out = bmp4mio.convert(png_bytes((10, 10), (255, 255, 255, 255)), 192, 128)
        self.assertEqual(Image.open(io.BytesIO(out)).size, (192, 128))

    def test_transparency_becomes_key_colour(self):
        out = bmp4mio.convert(png_bytes((16, 16), (0, 0, 0, 0)), 16, 16)
        self.assertEqual(set(Image.open(io.BytesIO(out)).convert("RGB").getdata()), {bmp4mio.TRANSPARENT})

    def test_comic(self):
        out = png2mio.convert({1: png_bytes((192, 128), (0, 0, 0, 255), "RGBA")}, "My comic")
        self.assertEqual(len(out), png2mio.FILE_SIZE)
        self.assertTrue(checksums_ok(out))
        self.assertEqual(miolib.decode_name(out[28:40]), "My comic")


class WebEntryPointTests(unittest.TestCase):
    def test_midi(self):
        res = web.midi(make_midi(), "dir\\scale.mid")
        self.assertEqual(res["parts"][0]["filename"], "scale.mio")
        self.assertEqual(len(res["parts"][0]["mio"]), 8192)

    def test_user_errors_are_reported_not_raised(self):
        self.assertIn("error", web.midi(b"", "a.mid"))
        self.assertIn("error", web.midi(b"hello", "a.txt"))
        self.assertIn("error", web.midi(b"hello", "a.mid"))
        self.assertIn("error", web.bmp(b"hello", "1"))
        self.assertIn("error", web.png({}, "x"))

    def test_bad_panel_is_named(self):
        res = web.png({1: png_bytes((4, 4), (0, 0, 0, 255)), 2: b"junk"}, "x")
        self.assertEqual(res["error"], "Panel 2 is not a valid image.")


if __name__ == "__main__":
    unittest.main()
