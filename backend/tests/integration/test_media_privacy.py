"""Uploaded originals keep their EXIF, so they never sit in the public path; old ones are moved out by a one-off command."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.modules.media import maintenance  # noqa: E402
from vendii.modules.media.service import original_key, variant_key  # noqa: E402

USER = uuid.UUID("00000000-0000-7000-8000-0000000e0001")
ACC = uuid.UUID("00000000-0000-7000-8000-0000000e0011")
PHOTO, CHAT, GONE = (uuid.UUID(f"00000000-0000-7000-8000-0000000e002{i}") for i in range(3))
SETTINGS = Settings.model_construct(s3_bucket="b")


class FakeS3:
    def __init__(self, keys: set[str]) -> None:
        self.keys = set(keys)

    def copy_object(self, Bucket: str, Key: str, CopySource: dict[str, str]) -> None:
        if CopySource["Key"] not in self.keys:
            raise RuntimeError("An error occurred (NoSuchKey)")
        self.keys.add(Key)

    def delete_object(self, Bucket: str, Key: str) -> None:
        self.keys.discard(Key)


@pytest.fixture
def s():
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{USER}', 'm@media.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES ('{ACC}', 'individual', '{USER}', 'M', 'AL');
      INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes, sha256, status) VALUES
        ('{PHOTO}', '{ACC}', '{USER}', 'image', 'listing', 'public/listing/{PHOTO}/original', 'image/jpeg', 1, 'a', 'ready'),
        ('{CHAT}', '{ACC}', '{USER}', 'image', 'message', 'public/message/{CHAT}/original', 'image/jpeg', 1, 'b', 'ready'),
        ('{GONE}', '{ACC}', '{USER}', 'image', 'listing', 'public/listing/{GONE}/original', 'image/jpeg', 1, 'c', 'ready');
      INSERT INTO media.variants (asset_id, variant, storage_key, width, height, bytes) VALUES
        ('{PHOTO}', 'card_640', 'public/listing/{PHOTO}/card_640.webp', 640, 480, 1),
        ('{CHAT}', 'card_640', 'public/message/{CHAT}/card_640.webp', 640, 480, 1);""")
    yield sess
    sess.rollback()
    sess.close()


def test_new_uploads_keep_originals_private_and_only_copies_public() -> None:
    a = uuid.uuid4()
    key = original_key("listing", a)
    assert key.startswith(f"private/listing/{a}/") and key.endswith("/original")
    assert key != original_key("listing", a)      # not derivable from the id a public photo's address shows
    assert variant_key("listing", a, "card_640", private=False) == f"public/listing/{a}/card_640.webp"
    assert variant_key("message", a, "card_640", private=True) == f"private/message/{a}/card_640.webp"


def test_the_clean_up_counts_first_and_moves_only_with_apply(s) -> None:
    storage = FakeS3({f"public/listing/{PHOTO}/original", f"public/message/{CHAT}/original",
                      f"public/listing/{PHOTO}/card_640.webp", f"public/message/{CHAT}/card_640.webp"})
    dry = asyncio.run(maintenance.secure_originals(SETTINGS, apply=False, client=storage))
    assert (dry.originals, dry.chat_files, dry.chat_copies) == (3, 1, 1)
    assert s.run(f"SELECT storage_key FROM media.assets WHERE id = '{PHOTO}'") == f"public/listing/{PHOTO}/original"

    rep = asyncio.run(maintenance.secure_originals(SETTINGS, apply=True, client=storage))
    assert (rep.originals, rep.chat_files, rep.chat_copies, rep.missing) == (3, 1, 1, [str(GONE)])
    stored = {s.run(f"SELECT storage_key FROM media.assets WHERE id = '{i}'") for i in (PHOTO, CHAT)}
    stored.add(s.run(f"SELECT storage_key FROM media.variants WHERE asset_id = '{CHAT}'"))
    assert storage.keys == stored | {f"public/listing/{PHOTO}/card_640.webp"}
    assert all(k.startswith("private/") and k.count("/") == 4 for k in stored)
    assert s.run("SELECT count(*) FROM media.assets WHERE storage_key LIKE 'public/%'") == "0"
    assert s.run(f"SELECT is_private FROM media.assets WHERE id = '{CHAT}'") == "t"
    # running it again changes nothing
    again = asyncio.run(maintenance.secure_originals(SETTINGS, apply=True, client=storage))
    assert (again.originals, again.chat_files, again.chat_copies) == (0, 0, 0)
