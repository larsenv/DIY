"""Shared helpers for the DIY MIO tools."""

import unicodedata
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"


def template(name: str) -> bytes:
    """Return a blank template record (z.mio = music, y.mio = comic)."""
    return (DATA_DIR / name).read_bytes()


def safe_name(name: str, limit: int = 12, default: str = "untitled") -> bytes:
    """Make a record name that fits the 12 byte ASCII name field."""
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    name = "".join(c for c in name if c.isprintable()).strip()
    return (name[:limit] or default).encode("ascii")


def fix_checksums(data: bytes) -> bytes:
    """Return `data` with the two MIO header checksums (bytes 16-23) recomputed.

    The game sums bytes 0-255 and bytes 256-end with the checksum fields
    themselves zeroed. Verified against genuine records.
    """
    buf = bytearray(data)
    buf[16:24] = bytes(8)
    first = sum(buf[:256])
    second = sum(buf[256:])
    buf[16:20] = (first & 0xFFFFFFFF).to_bytes(4, "little")
    buf[20:24] = (second & 0xFFFFFFFF).to_bytes(4, "little")
    return bytes(buf)


# The D.I.Y. font has numbered glyphs (the game stores them as two bytes, 0xDC 0x80 + n - 1).
# They are what the game itself uses for numbering, so they mark the parts of a split song.
PART_MARK_PREFIX = 0xDC
PART_MARK_BASE = 0x80
PART_MARK_COUNT = 15
PART_MARK_DISPLAY = "\u2460\u2461\u2462\u2463\u2464\u2465\u2466\u2467\u2468\u2469\u246a\u246b\u246c\u246d\u246e"


def part_mark(number: int) -> bytes:
    """Name-field bytes of the D.I.Y. numbered glyph for part `number` (1-15)."""
    number = min(max(number, 1), PART_MARK_COUNT)
    return bytes([PART_MARK_PREFIX, PART_MARK_BASE + number - 1])


def decode_name(raw: bytes) -> str:
    """Readable form of a name field, showing the D.I.Y. numbered glyphs as circled digits."""
    raw = raw.split(b"\0")[0]
    out = []
    i = 0
    while i < len(raw):
        if raw[i] == PART_MARK_PREFIX and i + 1 < len(raw) and PART_MARK_BASE <= raw[i + 1] < PART_MARK_BASE + PART_MARK_COUNT:
            out.append(PART_MARK_DISPLAY[raw[i + 1] - PART_MARK_BASE])
            i += 2
        else:
            out.append(bytes([raw[i]]).decode("ascii", "replace"))
            i += 1
    return "".join(out)
