"""One-off storage clean-up: move files uploaded before originals became private.

Until this release every upload's original sat under public/, readable by anyone who guessed its path next to a
public photo, EXIF (GPS, camera serial) included; chat photos, voice notes and documents were public too.
`vendii media secure-originals` moves those objects under private/ and points the database at the new keys.
It is safe to run more than once, and it does nothing without --apply.
"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass, field
from typing import Any

from vendii.config import Settings
from vendii.core import db

BATCH = 200


@dataclass
class Report:
    originals: int = 0
    chat_files: int = 0
    chat_copies: int = 0
    missing: list[str] = field(default_factory=list)


def _private(key: str) -> str:
    """public/<purpose>/<id>/<name> → private/<purpose>/<id>/<random>/<name>: on storage whose public address serves
    the whole bucket (R2), a path derived from the public photo's address would still be readable."""
    head, _, name = key.removeprefix("public/").rpartition("/")
    return f"private/{head}/{secrets.token_urlsafe(16)}/{name}"


async def _move(client: Any, bucket: str, old: str, new: str) -> bool:
    """Copy old → new. False when the old object is not in storage (an upload that never finished)."""
    try:
        await asyncio.to_thread(client.copy_object, Bucket=bucket, Key=new, CopySource={"Bucket": bucket, "Key": old})
    except Exception as exc:  # botocore ClientError
        if "NoSuchKey" in str(exc) or "Not Found" in str(exc) or "404" in str(exc):
            return False
        raise
    return True


async def secure_originals(settings: Settings, *, apply: bool, client: Any = None) -> Report:
    from vendii.modules.media.service import PRIVATE_PURPOSES, s3

    rep = Report()
    private = sorted(PRIVATE_PURPOSES)
    if not apply:  # dry run: count only, touch nothing
        async with db.read_only() as conn:
            rep.originals = int(await db.fetch_val(conn, "SELECT count(*) FROM media.assets WHERE storage_key LIKE 'public/%' "
                                                         "AND status <> 'uploaded'") or 0)
            rep.chat_copies = int(await db.fetch_val(
                conn, "SELECT count(*) FROM media.variants v JOIN media.assets a ON a.id = v.asset_id "
                      "WHERE a.purpose = ANY(:p) AND v.storage_key LIKE 'public/%'", {"p": private}) or 0)
            rep.chat_files = int(await db.fetch_val(
                conn, "SELECT count(*) FROM media.assets WHERE purpose = ANY(:p) AND NOT is_private", {"p": private}) or 0)
        return rep
    client = client or s3(settings)
    bucket = settings.s3_bucket
    stale: list[str] = []  # old public objects to delete once the database points elsewhere

    # 1. Originals of every purpose. Unfinished uploads ('uploaded') still wait for their PUT at the old key.
    while True:
        async with db.transaction() as conn:
            rows = await db.fetch_all(
                conn, "SELECT id, storage_key FROM media.assets WHERE storage_key LIKE 'public/%' "
                      "AND status <> 'uploaded' ORDER BY id LIMIT :n FOR UPDATE SKIP LOCKED", {"n": BATCH})
            if not rows:
                break
            rep.originals += len(rows)
            for r in rows:
                old, new = r["storage_key"], _private(r["storage_key"])
                if await _move(client, bucket, old, new):
                    stale.append(old)
                else:
                    rep.missing.append(str(r["id"]))
                await db.execute(conn, "UPDATE media.assets SET storage_key = :k WHERE id = :id", {"k": new, "id": r["id"]})

    # 2. Chat files (and any other private purpose) whose processed copies are still public.
    while True:
        async with db.transaction() as conn:
            rows = await db.fetch_all(
                conn, "SELECT v.asset_id, v.variant, v.storage_key FROM media.variants v JOIN media.assets a ON a.id = v.asset_id "
                      "WHERE a.purpose = ANY(:p) AND v.storage_key LIKE 'public/%' ORDER BY v.asset_id LIMIT :n "
                      "FOR UPDATE OF v SKIP LOCKED", {"p": private, "n": BATCH})
            if not rows:
                break
            rep.chat_copies += len(rows)
            for r in rows:
                old, new = r["storage_key"], _private(r["storage_key"])
                if await _move(client, bucket, old, new):
                    stale.append(old)
                await db.execute(conn, "UPDATE media.variants SET storage_key = :k WHERE asset_id = :a AND variant = :v",
                                 {"k": new, "a": r["asset_id"], "v": r["variant"]})
    async with db.transaction() as conn:
        rep.chat_files = await db.execute(
            conn, "UPDATE media.assets SET is_private = true WHERE purpose = ANY(:p) AND NOT is_private RETURNING id",
            {"p": private})

    # 3. Only now remove the public copies, so a crash never leaves a row pointing at nothing.
    for old in stale:
        await asyncio.to_thread(client.delete_object, Bucket=bucket, Key=old)
    return rep
