"""Image processing: decode safely, strip metadata (EXIF GPS!), make variants, perceptual hashes.

Pure functions over bytes, so they run in the worker and in tests the same way.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageOps

try:  # iPhone photos arrive as HEIC; Pillow reads them only through this plugin
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover - optional in minimal environments
    pass

Image.MAX_IMAGE_PIXELS = 60_000_000  # decompression-bomb guard (~60 MP)

VARIANTS: dict[str, int] = {"thumb_320": 320, "card_640": 640, "full_1600": 1600}
WATERMARKED = {"card_640", "full_1600"}   # what buyers see; the tiny thumbnail and the stored original stay clean
WATERMARK_FILE = Path(__file__).parent / "assets" / "watermark.png"
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "HEIF", "MPO"}


class ImageRejected(ValueError):
    pass


@dataclass(frozen=True)
class Variant:
    name: str
    data: bytes
    width: int
    height: int
    mime: str = "image/webp"


@dataclass(frozen=True)
class Processed:
    width: int
    height: int
    sha256: str
    dhash: int
    phash: int
    variants: list[Variant]


def _signed64(v: int) -> int:
    """Postgres BIGINT is signed; store the 64-bit hash as two's complement."""
    return v - (1 << 64) if v >= 1 << 63 else v


def dhash(img: Image.Image, size: int = 8) -> int:
    g = img.convert("L").resize((size + 1, size), Image.Resampling.LANCZOS)
    px = list(g.tobytes())  # mode L: one byte per pixel
    bits = 0
    for row in range(size):
        for col in range(size):
            left, right = px[row * (size + 1) + col], px[row * (size + 1) + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return _signed64(bits)


def phash(img: Image.Image) -> int:
    """DCT perceptual hash (32x32 → top-left 8x8 low frequencies vs median)."""
    import math

    n = 32
    g = img.convert("L").resize((n, n), Image.Resampling.LANCZOS)
    flat_px = list(g.tobytes())
    px = [flat_px[i * n:(i + 1) * n] for i in range(n)]
    cos = [[math.cos((2 * x + 1) * u * math.pi / (2 * n)) for x in range(n)] for u in range(8)]
    rows = [[sum(px[y][x] * cos[u][x] for x in range(n)) for u in range(8)] for y in range(n)]
    dct = [[sum(rows[y][u] * cos[v][y] for y in range(n)) for u in range(8)] for v in range(8)]
    flat = [dct[v][u] for v in range(8) for u in range(8)][1:]  # drop DC term
    median = sorted(flat)[len(flat) // 2]
    bits = 0
    for value in [*flat, 0.0]:
        bits = (bits << 1) | (1 if value > median else 0)
    return _signed64(bits)


def hamming(a: int, b: int) -> int:
    return bin((a ^ b) & ((1 << 64) - 1)).count("1")


SQUARE_PURPOSES = {"avatar", "logo"}
SQUARE_VARIANTS: dict[str, int] = {"square_96": 96, "square_256": 256, "square_512": 512}
WIDE_PURPOSES = {"cover"}
WIDE_VARIANTS: dict[str, tuple[int, int]] = {"cover_960": (960, 320), "cover_1920": (1920, 640)}


@lru_cache(maxsize=1)
def _watermark_source() -> Image.Image | None:
    try:
        return Image.open(WATERMARK_FILE).convert("RGBA")
    except OSError:  # pragma: no cover - asset missing from a stripped build
        return None


def watermark(img: Image.Image) -> Image.Image:
    """VENDII mark in the bottom corner: about a fifth of the photo's width (never tiny, never huge), a small
    margin, slightly see-through. Returns a new image; hashes are taken from the clean photo, not this one."""
    src = _watermark_source()
    if src is None:
        return img
    w, h = img.size
    mw = max(96, min(int(w * 0.22), int(h * 0.55 * src.width / src.height)))
    mark = src.resize((mw, max(1, round(src.height * mw / src.width))), Image.Resampling.LANCZOS)
    alpha = mark.getchannel("A").point(lambda v: int(v * 0.9))
    mark.putalpha(alpha)
    margin = max(10, int(min(w, h) * 0.03))
    out = img.convert("RGBA")
    out.alpha_composite(mark, (w - mark.width - margin, h - mark.height - margin))
    return out if img.mode == "RGBA" else out.convert("RGB")


def process(data: bytes, purpose: str = "listing", *, add_watermark: bool = False) -> Processed:
    try:
        img: Image.Image = Image.open(io.BytesIO(data))
        fmt = img.format or ""
        img.load()
    except Exception as exc:
        raise ImageRejected("not a readable image") from exc
    if fmt not in ALLOWED_FORMATS:
        raise ImageRejected(f"format {fmt or 'unknown'} not allowed")
    img = ImageOps.exif_transpose(img)  # apply camera rotation, then drop all metadata
    if img.mode not in {"RGB", "RGBA"}:
        img = img.convert("RGB")
    w, h = img.size
    if min(w, h) < 200:
        raise ImageRejected("image is too small (min 200px)")
    variants = []
    for name, edge in VARIANTS.items():
        copy = img.copy()
        copy.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        if add_watermark and purpose == "listing" and name in WATERMARKED:
            copy = watermark(copy)
        out = io.BytesIO()
        copy.save(out, format="WEBP", quality=82, method=5)  # re-encoding writes no EXIF
        variants.append(Variant(name, out.getvalue(), copy.width, copy.height))
    if purpose in SQUARE_PURPOSES:  # avatars and logos: centre-cropped squares; logos keep transparency
        for name, edge in SQUARE_VARIANTS.items():
            sq = ImageOps.fit(img, (edge, edge), Image.Resampling.LANCZOS) if purpose == "avatar" \
                else _pad_square(img, edge)
            out = io.BytesIO()
            sq.save(out, format="WEBP", quality=88, method=5, lossless=purpose == "logo")
            variants.append(Variant(name, out.getvalue(), edge, edge))
    if purpose in WIDE_PURPOSES:
        for name, size in WIDE_VARIANTS.items():
            wide = ImageOps.fit(img, size, Image.Resampling.LANCZOS, centering=(0.5, 0.45))
            out = io.BytesIO()
            wide.save(out, format="WEBP", quality=80, method=5)
            variants.append(Variant(name, out.getvalue(), *size))
    return Processed(w, h, hashlib.sha256(data).hexdigest(), dhash(img), phash(img), variants)


def _pad_square(img: Image.Image, edge: int) -> Image.Image:
    """Fit a logo inside a transparent square without cropping any of it."""
    logo = img.convert("RGBA")
    logo.thumbnail((int(edge * 0.86), int(edge * 0.86)), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (edge, edge), (0, 0, 0, 0))
    canvas.paste(logo, ((edge - logo.width) // 2, (edge - logo.height) // 2), logo)
    return canvas
