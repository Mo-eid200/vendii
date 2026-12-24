"""Uploads go straight from the client to object storage (R2/MinIO) with a presigned PUT; the API
never proxies bytes. Flow: create → PUT to url → complete → worker processes → status 'ready'."""

from __future__ import annotations

import secrets
import uuid
from functools import lru_cache
from typing import Any, Literal

from pydantic import BaseModel, Field

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, NotFound, ValidationFailed
from vendii.core.ids import uuid7
from vendii.core.outbox import emit

MIME = {
    "image": {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"},
    "video": {"video/mp4", "video/quicktime", "video/webm"},
    "document": {"application/pdf", "application/msword", "text/plain",
                 "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                 "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    "audio": {"audio/mpeg", "audio/mp4", "audio/ogg", "audio/webm"},
}
# Files only their owner (and, for chat files, the people in that conversation) may see: served by short-lived
# signed links, never from the public bucket path.
PRIVATE_PURPOSES = {"verification", "deal_document", "message"}
SIGNED_URL_TTL_S = 3600


class UploadIn(BaseModel):
    kind: Literal["image", "video", "audio", "document"]
    purpose: Literal["listing", "avatar", "logo", "cover", "message", "deal_document", "verification", "ad_creative", "review"]
    mime_type: str = Field(max_length=100)
    bytes: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class UploadOut(BaseModel):
    asset_id: uuid.UUID
    upload_url: str
    headers: dict[str, str]
    expires_in: int


@lru_cache
def _s3(endpoint: str, region: str, key_id: str, secret: str) -> Any:
    import boto3
    from botocore.config import Config

    return boto3.client("s3", endpoint_url=endpoint, region_name=region, aws_access_key_id=key_id,
                        aws_secret_access_key=secret, config=Config(signature_version="s3v4"))


def s3(settings: Settings) -> Any:
    return _s3(settings.s3_endpoint_url, settings.s3_region, settings.s3_access_key_id,
               settings.s3_secret_access_key.get_secret_value())


def public_url(settings: Settings, storage_key: str) -> str:
    return f"{settings.s3_public_url.rstrip('/')}/{storage_key}"


def signed_url(settings: Settings, storage_key: str, ttl_s: int = SIGNED_URL_TTL_S) -> str:
    return str(s3(settings).generate_presigned_url(
        "get_object", Params={"Bucket": settings.s3_bucket, "Key": storage_key}, ExpiresIn=ttl_s))


def original_key(purpose: str, asset_id: uuid.UUID | str) -> str:
    """The uploaded file as sent, with its EXIF (GPS, camera serial) intact: always outside the public path.
    Only the processed copies (EXIF stripped, resized) are ever public. The random part matters where the storage's
    public address serves the whole bucket (Cloudflare R2 has no per-folder rule): a public photo's address names
    the asset id, so the original must not be findable from the id alone."""
    return f"private/{purpose}/{asset_id}/{secrets.token_urlsafe(16)}/original"


def variant_key(purpose: str, asset_id: uuid.UUID | str, name: str, *, private: bool) -> str:
    return f"{'private' if private else 'public'}/{purpose}/{asset_id}/{name}.webp"


def max_upload_bytes(settings: Settings, kind: str, purpose: str) -> int:
    """A listing video (up to 30 seconds, filmed on a phone) is bigger than any photo; everything else keeps the
    general limit."""
    if kind == "video" and purpose == "listing":
        return max(settings.upload_max_bytes, settings.listing_video_max_bytes)
    return settings.upload_max_bytes


async def create_upload(settings: Settings, ctx: RequestContext, body: UploadIn) -> UploadOut:
    account_id = ctx.actor.require_account()
    if body.mime_type not in MIME[body.kind]:
        raise ValidationFailed("file type not allowed", code="mime_not_allowed", details={"allowed": sorted(MIME[body.kind])})
    max_bytes = max_upload_bytes(settings, body.kind, body.purpose)
    if body.bytes > max_bytes:
        raise ValidationFailed("file is too large", code="too_large", details={"max_bytes": max_bytes})
    asset_id = uuid7()
    private = body.purpose in PRIVATE_PURPOSES
    key = original_key(body.purpose, asset_id)
    async with db.transaction(ctx) as conn:
        pending = await db.fetch_val(conn, "SELECT count(*) FROM media.assets WHERE owner_account_id = :a "
                                           "AND status = 'uploaded' AND created_at > now() - interval '1 hour'",
                                     {"a": account_id})
        if pending > 200:
            raise ValidationFailed("too many unfinished uploads", code="too_many_uploads")
        await db.execute(
            conn,
            "INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes, "
            "sha256, is_private) VALUES (:id, :a, :u, :k, :p, :key, :m, :b, :sha, :priv)",
            {"id": asset_id, "a": account_id, "u": ctx.actor.user_id, "k": body.kind, "p": body.purpose, "key": key,
             "m": body.mime_type, "b": body.bytes, "sha": body.sha256, "priv": private},
        )
    url = s3(settings).generate_presigned_url(
        "put_object",
        Params={"Bucket": settings.s3_bucket, "Key": key, "ContentType": body.mime_type,
                "ContentLength": body.bytes},
        ExpiresIn=900,
    )
    return UploadOut(asset_id=asset_id, upload_url=url, headers={"Content-Type": body.mime_type}, expires_in=900)


async def complete_upload(settings: Settings, ctx: RequestContext, asset_id: uuid.UUID) -> dict[str, Any]:
    account_id = ctx.actor.require_account()
    try:
        head = s3(settings).head_object(Bucket=settings.s3_bucket, Key=await _key(asset_id, account_id))
    except Exception as exc:  # botocore ClientError
        raise ValidationFailed("upload not found in storage — PUT the file first", code="upload_missing") from exc
    async with db.transaction(ctx) as conn:
        row = await db.fetch_one(conn, "SELECT bytes, status FROM media.assets WHERE id = :id FOR UPDATE", {"id": asset_id})
        assert row is not None
        if int(head["ContentLength"]) != row["bytes"]:
            raise ValidationFailed("uploaded size does not match", code="size_mismatch")
        if row["status"] == "uploaded":
            await db.execute(conn, "UPDATE media.assets SET status = 'processing' WHERE id = :id", {"id": asset_id})
            await emit(conn, ctx, event_type="media.uploaded", aggregate_type="media", aggregate_id=asset_id)
    if settings.media_inline_processing:
        return await process_now(settings, asset_id)
    return {"asset_id": asset_id, "status": "processing"}


async def process_now(settings: Settings, asset_id: uuid.UUID) -> dict[str, Any]:
    """Make the variants inside the request (a few hundred ms for a photo) so uploads finish even where no
    background worker runs. The worker's own media.uploaded handler then finds the asset ready and skips it."""
    from vendii.core.logging import log
    from vendii.workers.consumers import Event, media_processor

    try:
        await media_processor(settings, Event(id="inline", type="media.uploaded", aggregate_type="media",
                                              aggregate_id=asset_id, actor_account_id="", payload={}))
    except Exception:
        # Leave it 'processing': the worker (if any) retries from the outbox event.
        log.exception("media_inline_processing_failed", asset_id=str(asset_id))
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, "SELECT status, moderation->>'rejected' AS reason FROM media.assets "
                                       "WHERE id = :id", {"id": asset_id})
    out: dict[str, Any] = {"asset_id": asset_id, "status": (row or {}).get("status") or "processing"}
    if row and row["status"] == "rejected" and row["reason"]:
        out["reason"] = row["reason"]   # e.g. too_long: the uploader says why
    return out


async def _key(asset_id: uuid.UUID, account_id: uuid.UUID) -> str:
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, "SELECT storage_key, owner_account_id FROM media.assets WHERE id = :id",
                                 {"id": asset_id})
    if row is None:
        raise NotFound("asset not found")
    if row["owner_account_id"] != account_id:
        raise Forbidden("not your file")
    return str(row["storage_key"])


async def get_asset(settings: Settings, ctx: RequestContext, asset_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        a = await db.fetch_one(conn, "SELECT id, owner_account_id, kind, purpose, status, width, height, is_private, "
                                     "duration_ms, moderation->>'rejected' AS reason, storage_key "
                                     "FROM media.assets WHERE id = :id", {"id": asset_id})
        if a is None:
            raise NotFound("asset not found")
        variants = await db.fetch_all(conn, "SELECT variant, storage_key, width, height FROM media.variants "
                                            "WHERE asset_id = :id", {"id": asset_id})
    if a["is_private"] and a["owner_account_id"] != ctx.actor.account_id:
        raise Forbidden("this file is private")
    if a["is_private"]:
        urls = {v["variant"]: signed_url(settings, v["storage_key"], 300) for v in variants}
    else:
        urls = {v["variant"]: public_url(settings, v["storage_key"]) for v in variants}
    out: dict[str, Any] = {"id": a["id"], "kind": a["kind"], "status": a["status"], "width": a["width"], "height": a["height"],
                           "urls": urls}
    if a["kind"] == "video":
        out["duration_ms"] = a["duration_ms"]
    if a["status"] == "rejected" and a["reason"] and a["owner_account_id"] == ctx.actor.account_id:
        out["reason"] = a["reason"]
    return out
