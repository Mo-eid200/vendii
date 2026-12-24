"""A listing video through the real upload pipeline: a clip of up to 30 seconds becomes a public MP4 without its
metadata plus a poster; a longer clip, or a file changed after upload, is refused with a reason the uploader shows."""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

from tests.harness import pgsession

pytestmark = [
    pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database"),
    pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg"),
]

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.modules.media import service as media  # noqa: E402

USER = uuid.UUID("00000000-0000-7000-8000-0000000d0001")
ACC = uuid.UUID("00000000-0000-7000-8000-0000000d0011")
SETTINGS = Settings.model_construct(s3_bucket="b", s3_public_url="https://media.test", media_inline_processing=True)


class FakeS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.types: dict[str, str] = {}

    def download_file(self, Bucket: str, Key: str, Filename: str) -> None:
        Path(Filename).write_bytes(self.objects[Key])

    def upload_file(self, Filename: str, Bucket: str, Key: str, ExtraArgs: dict[str, str]) -> None:
        self.objects[Key] = Path(Filename).read_bytes()
        self.types[Key] = ExtraArgs["ContentType"]

    def upload_fileobj(self, fileobj, Bucket: str, Key: str, ExtraArgs: dict[str, str]) -> None:  # type: ignore[no-untyped-def]
        self.objects[Key] = fileobj.read()
        self.types[Key] = ExtraArgs["ContentType"]


@pytest.fixture
def s(monkeypatch):
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{USER}', 'v@video.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code)
        VALUES ('{ACC}', 'individual', '{USER}', 'V', 'AL');""")
    storage = FakeS3()
    monkeypatch.setattr(media, "s3", lambda settings: storage)
    sess.storage = storage
    yield sess
    sess.rollback()
    sess.close()


def clip(tmp: Path, seconds: int) -> bytes:
    out = tmp / f"clip{seconds}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10", "-f", "lavfi",
                    "-i", "sine", "-t", str(seconds), "-c:v", "libx264", "-c:a", "aac",
                    "-metadata", "location=+41.3275+019.8187/", str(out)], check=True)
    return out.read_bytes()


def uploaded(s, data: bytes, sha: str | None = None) -> uuid.UUID:
    aid = uuid.uuid4()
    key = f"private/listing/{aid}/secret/original"
    s.storage.objects[key] = data
    s.run(f"""INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes,
                sha256, status) VALUES ('{aid}', '{ACC}', '{USER}', 'video', 'listing', '{key}', 'video/mp4', {len(data)},
                '{sha or hashlib.sha256(data).hexdigest()}', 'processing')""")
    return aid


def test_a_short_clip_becomes_a_public_mp4_and_poster(s, tmp_path) -> None:
    aid = uploaded(s, clip(tmp_path, 3))
    out = asyncio.run(media.process_now(SETTINGS, aid))
    assert out["status"] == "ready" and "reason" not in out
    row = s.query(f"SELECT duration_ms, width, height, exif_stripped FROM media.assets WHERE id = '{aid}'", None)[0]
    assert 2900 <= row["duration_ms"] <= 3100 and (row["width"], row["height"]) == (320, 240) and row["exif_stripped"]
    keys = {r["variant"]: r["storage_key"] for r in s.query(
        f"SELECT variant, storage_key FROM media.variants WHERE asset_id = '{aid}'", None)}
    assert keys == {"video": f"public/listing/{aid}/video.mp4", "poster": f"public/listing/{aid}/poster.webp"}
    assert s.storage.types[keys["video"]] == "video/mp4" and s.storage.types[keys["poster"]] == "image/webp"
    assert b"41.3275" not in s.storage.objects[keys["video"]]


def test_a_clip_over_thirty_seconds_is_refused_with_its_reason(s, tmp_path) -> None:
    aid = uploaded(s, clip(tmp_path, 32))
    out = asyncio.run(media.process_now(SETTINGS, aid))
    assert out == {"asset_id": aid, "status": "rejected", "reason": "too_long"}
    assert not s.query(f"SELECT 1 FROM media.variants WHERE asset_id = '{aid}'", None)


def test_the_owner_can_allow_longer_clips(s, tmp_path) -> None:
    s.run("INSERT INTO admin.settings (key, value) VALUES ('listing.video_max_seconds', '40') "
          "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value")
    aid = uploaded(s, clip(tmp_path, 32))
    assert asyncio.run(media.process_now(SETTINGS, aid))["status"] == "ready"


def test_a_file_swapped_after_upload_is_refused(s, tmp_path) -> None:
    aid = uploaded(s, clip(tmp_path, 2), sha="0" * 64)
    assert asyncio.run(media.process_now(SETTINGS, aid))["reason"] == "changed"


def test_a_listing_video_may_be_bigger_than_a_photo_but_not_unbounded() -> None:
    settings = Settings.model_construct(upload_max_bytes=25 << 20, listing_video_max_bytes=100 << 20)
    assert media.max_upload_bytes(settings, "video", "listing") == 100 << 20
    assert media.max_upload_bytes(settings, "video", "message") == 25 << 20
    assert media.max_upload_bytes(settings, "image", "listing") == 25 << 20
