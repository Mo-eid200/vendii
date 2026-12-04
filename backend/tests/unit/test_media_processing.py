from __future__ import annotations

import io

import pytest
from PIL import Image, ImageDraw, ImageFilter

from vendii.modules.media.processing import ImageRejected, hamming, process


def photo(seed: int = 0, size: tuple[int, int] = (1200, 900), exif_gps: bool = False, fmt: str = "JPEG") -> bytes:
    img = Image.new("RGB", size, (200, 190, 170))
    d = ImageDraw.Draw(img)
    for i in range(12):
        x = (i * 97 + seed * 31) % size[0]
        d.rectangle([x, 100 + i * 50, x + 220, 180 + i * 50], fill=((i * 40 + seed) % 255, 90, 160))
    buf = io.BytesIO()
    if exif_gps:
        exif = Image.Exif()
        exif[0x010F] = "PhoneMaker"                      # Make
        exif.get_ifd(0x8825)[2] = (41.0, 19.0, 4.0)      # GPSLatitude
        img.save(buf, format=fmt, exif=exif)
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


def test_variants_have_no_metadata():
    raw = photo(exif_gps=True)
    assert Image.open(io.BytesIO(raw)).getexif(), "fixture must carry EXIF"
    out = process(raw)
    assert [v.name for v in out.variants] == ["thumb_320", "card_640", "full_1600"]
    for v in out.variants:
        img = Image.open(io.BytesIO(v.data))
        assert img.format == "WEBP"
        assert not img.getexif(), f"{v.name} still has EXIF"
        assert max(img.size) <= int(v.name.split("_")[1])


def test_near_duplicate_photos_have_close_hashes():
    a = process(photo(seed=1))
    # same photo, re-encoded smaller and slightly blurred (what scammers do with stolen photos)
    img = Image.open(io.BytesIO(photo(seed=1))).resize((800, 600)).filter(ImageFilter.GaussianBlur(1))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=60)
    b = process(buf.getvalue())
    c = process(photo(seed=77))
    assert hamming(a.dhash, b.dhash) <= 6
    assert hamming(a.dhash, c.dhash) > 6


def test_rejects_tiny_and_non_images():
    with pytest.raises(ImageRejected):
        process(photo(size=(120, 120)))
    with pytest.raises(ImageRejected):
        process(b"%PDF-1.7 not an image")
    with pytest.raises(ImageRejected):
        process(photo(fmt="GIF"))
