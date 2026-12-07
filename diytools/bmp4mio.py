"""Image -> 14 colour DIY palette BMP (for microgame cels and backgrounds)."""

import io
import sys

from PIL import Image, ImageOps

HEX_COLORS = (
    "#000000", "#F3D9A0", "#ECAB4B", "#B2501F", "#E43122", "#BB6DE1", "#58BDC6",
    "#3A67BA", "#408E56", "#88CE52", "#F8F873", "#787878", "#C0C0C0", "#FFFFFF",
)
MAX_PIXELS = 80_000_000  # decompression bomb guard; the browser build lowers it to fit in WebAssembly memory
TRANSPARENT = (55, 126, 127)  # #377E7F, the DIY transparency key

SIZES = {
    "1": (16, 16),
    "2": (32, 32),
    "3": (48, 48),
    "4": (64, 64),
    "5": (192, 128),
}


def convert(data: bytes, width: int, height: int) -> bytes:
    """Return a BMP of `data` fitted to width x height using the DIY palette."""
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    with Image.open(io.BytesIO(data)) as img:
        img.seek(0)  # first frame of animations
        source = ImageOps.exif_transpose(img).convert("RGBA")

    # Resize premultiplied so see-through pixels do not bleed into the edges.
    source = source.convert("RGBa")
    if width == 192:  # backgrounds are exactly 192x128
        source = source.resize((192, 128), Image.LANCZOS)
    elif source.width > width or source.height > height:
        source.thumbnail((width, height), Image.LANCZOS)
    else:
        # a small sprite is scaled up to fill the cel (nearest keeps pixel art crisp);
        # thumbnail() alone only shrinks and left such cels smaller than the size asked for
        scale = min(width / source.width, height / source.height)
        source = source.resize(
            (max(1, round(source.width * scale)), max(1, round(source.height * scale))), Image.NEAREST
        )
    source = source.convert("RGBA")

    alpha = source.getchannel("A")
    flat = Image.new("RGB", source.size, (255, 255, 255))
    flat.paste(source, mask=alpha)

    palette = Image.new("P", (1, 1))
    palette.putpalette([int(c[i : i + 2], 16) for c in HEX_COLORS for i in (1, 3, 5)])
    result = flat.quantize(palette=palette).convert("RGB")

    # see-through pixels and pure black (the key colour) become transparent
    out = list(result.getdata())
    for i, (r, g, b, a) in enumerate(source.getdata()):
        if a < 128 or (r, g, b) == (0, 0, 0):
            out[i] = TRANSPARENT
    result.putdata(out)

    buf = io.BytesIO()
    result.save(buf, format="BMP")
    return buf.getvalue()


def main() -> None:
    if len(sys.argv) != 5:
        sys.exit("Usage: bmp4mio.py <input> <width> <height> <output.bmp>")
    with open(sys.argv[1], "rb") as f:
        out = convert(f.read(), int(sys.argv[2]), int(sys.argv[3]))
    with open(sys.argv[4], "wb") as f:
        f.write(out)


if __name__ == "__main__":
    main()
