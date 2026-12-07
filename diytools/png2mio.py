"""Four PNG panels -> DIY comic record (.mio)."""

import io
import sys

from PIL import Image, ImageOps

from .miolib import fix_checksums, safe_name, template

MAX_PIXELS = 80_000_000  # decompression bomb guard; the browser build lowers it
WIDTH, HEIGHT = 192, 128
PANEL_SIZE = 3072  # 192x128 1bpp, stored as 8x8 tiles
HEADER_SIZE = 256
FILE_SIZE = 14336

HEADER = bytes.fromhex(
    "110011000000000044534D494F5F530059200000F41406000EA5903A00000000000000000000000000000000000000000000000000706E67326D696F000000000000000000000000706E67326D696F000000000000000000000000706E67326D696F0000000000000000"
)


def _load_panel(data: bytes | None) -> Image.Image:
    """Return the panel as a 1-bit image (0 = ink), blank if missing/invalid."""
    if data:
        Image.MAX_IMAGE_PIXELS = MAX_PIXELS
        try:
            with Image.open(io.BytesIO(data)) as img:
                img = ImageOps.exif_transpose(img).convert("RGBA")
                flat = Image.new("RGBA", img.size, (255, 255, 255, 255))
                flat.alpha_composite(img)
                return flat.convert("L").resize((WIDTH, HEIGHT), Image.LANCZOS).convert("1")
        except Exception:
            pass
    return Image.new("1", (WIDTH, HEIGHT), 255)


def convert(panels: dict[int, bytes], name: str) -> bytes:
    """`panels` maps slot 1-4 to image bytes; empty slots stay blank."""
    mio = bytearray(template("y.mio")[:FILE_SIZE])
    mio.extend(bytes(FILE_SIZE - len(mio)))

    for panel in range(4):
        px = _load_panel(panels.get(panel + 1)).load()
        base = HEADER_SIZE + panel * PANEL_SIZE
        for y in range(HEIGHT):
            for tile_x in range(0, WIDTH, 8):
                value = 0
                for bit in range(8):
                    value |= (1 if px[tile_x + bit, y] == 0 else 0) << (7 - bit)
                mio[base + (y // 8) * WIDTH + tile_x + (y % 8)] = value

    mio[: len(HEADER)] = HEADER
    mio[28:40] = safe_name(name, default="comic").ljust(12, b"\0")
    mio[207:214] = b"pngm\x00\x00\x00"
    return fix_checksums(bytes(mio))


def main() -> None:
    if len(sys.argv) < 4:
        sys.exit("Usage: png2mio.py <name> <output.mio> <panel1.png> [panel2 ...]")
    panels = {}
    for slot, path in enumerate(sys.argv[3:7], start=1):
        with open(path, "rb") as f:
            panels[slot] = f.read()
    with open(sys.argv[2], "wb") as f:
        f.write(convert(panels, sys.argv[1]))


if __name__ == "__main__":
    main()
