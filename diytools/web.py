"""Entry points used by the browser build (Pyodide).

Every function takes plain bytes / str / int and returns a plain dict, so the
JavaScript side never has to know anything about the converters. User mistakes
(bad file, wrong type, ...) are reported as ``{"error": "..."}`` instead of raising.
"""

import io
import os
import traceback

from PIL import Image

from . import bmp4mio, midi2mio, png2mio, tracker2midi
from .miolib import decode_name

# the browser has far less memory than the old server: 4 bytes a pixel, several copies in flight
IMAGE_PIXEL_LIMIT = 24_000_000
bmp4mio.MAX_PIXELS = png2mio.MAX_PIXELS = IMAGE_PIXEL_LIMIT

MAX_MIDI_PARTS = 12  # a song longer than 12 * 48 bars is cut off
MIDI_EXTENSIONS = (".mid", ".midi", ".kar", ".smf")


def _bytes(value) -> bytes:
    """bytes from whatever Pyodide hands over for a JavaScript Uint8Array."""
    if value is None:
        return b""
    if hasattr(value, "to_bytes"):  # JsProxy of a typed array
        return value.to_bytes()
    return bytes(value)


def _stem(filename: str) -> str:
    base = os.path.basename(filename.replace("\\", "/"))
    return base.rsplit(".", 1)[0] or "midi2mio"


def midi(data: bytes, filename: str) -> dict:
    """MIDI file or tracker module -> one .mio record per 48 bars of the song."""
    data = _bytes(data)
    if not data:
        return {"error": "Choose a MIDI file to upload."}
    lower = filename.lower()
    if not lower.endswith(MIDI_EXTENSIONS + tracker2midi.EXTENSIONS):
        return {
            "error": "The file must be a MIDI file (.mid, .midi, .kar, .smf) "
            "or a tracker module (.mod, .s3m, .xm, .it)."
        }
    name = os.path.basename(filename.replace("\\", "/"))
    if lower.endswith(tracker2midi.EXTENSIONS):
        try:
            data = tracker2midi.convert(data, name)
        except Exception:
            traceback.print_exc()  # shows up in the browser console
            return {"error": "That does not look like a valid tracker module with notes in it."}
    try:
        results = [midi2mio.convert(data, name, 0)]
        for part in range(1, min(results[0].parts, MAX_MIDI_PARTS)):
            results.append(midi2mio.convert(data, name, part))
    except Exception:
        traceback.print_exc()  # shows up in the browser console
        return {"error": "That does not look like a valid MIDI file with notes in it."}

    stem = _stem(name)
    parts = []
    for number, res in enumerate(results, start=1):
        seconds = res.blocks * midi2mio.STEPS * 15 / res.bpm  # a step is 15 / bpm seconds
        parts.append(
            {
                "number": number,
                "mio": res.mio,
                "name": res.name,
                "filename": f"{stem}.mio" if len(results) == 1 else f"{stem}_part{number}.mio",
                "bpm": res.bpm,
                "blocks": res.blocks,
                "bars": res.blocks * 2,
                "swing": res.swing,
                "seconds": round(seconds, 2),
            }
        )
    return {"kind": "midi", "parts": parts, "total_parts": results[0].parts, "midi": data}


def bmp(data: bytes, size: str = "1") -> dict:
    """Image -> 14 colour D.I.Y. BMP of the chosen cel size."""
    data = _bytes(data)
    if not data:
        return {"error": "Choose an image to upload."}
    width, height = bmp4mio.SIZES.get(str(size), bmp4mio.SIZES["1"])
    try:
        out = bmp4mio.convert(data, width, height)
    except Exception:
        traceback.print_exc()  # shows up in the browser console
        return {"error": "That does not look like a valid image."}
    return {"kind": "bmp", "bmp": out, "filename": f"cel_{width}x{height}.bmp"}


def png(panels: dict, name: str = "comic") -> dict:
    """Up to four panel images (slot 1-4 -> bytes) -> comic record."""
    if hasattr(panels, "to_py"):
        panels = panels.to_py()
    panels = {int(slot): _bytes(data) for slot, data in panels.items()}
    panels = {slot: data for slot, data in panels.items() if data}
    if not panels:
        return {"error": "Choose at least one panel image."}
    for slot, data in sorted(panels.items()):
        try:  # png2mio quietly turns an unreadable panel into a blank one; tell the user instead
            with Image.open(io.BytesIO(data)) as img:
                img.verify()
        except Exception:
            return {"error": f"Panel {slot} is not a valid image."}
    try:
        out = png2mio.convert(panels, name or "comic")
    except Exception:
        traceback.print_exc()  # shows up in the browser console
        return {"error": "Conversion failed. Check that the panels are valid images."}
    return {
        "kind": "png",
        "mio": out,
        "name": decode_name(out[28:40]),
        "filename": f"{_stem(name or 'comic')}.mio",
    }
