"""Announcements by email: VENDII news, product updates and offers, written in the dashboard (like OpenQCore's).

One announcement has a version per language (subject, inbox preview line, title, body in a tiny markdown, button)
and an audience: everyone, people or businesses, one country, some languages. Only people who turned "VENDII news
and offers" on get it: that kind is opt-in (prefs.OPT_IN), the "all emails off" switch still wins, and suppressed
addresses (hard bounces, spam complaints) are skipped by send_email itself.

Sending takes a snapshot of who gets it (one row each), then the worker sends a batch a minute from news@ with a
one-click unsubscribe (RFC 8058) and an idempotency key, so a retry never mails anyone twice. A test send goes only to
the staff member's own address, and nothing goes out until someone with ads.write presses Send.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, NotFound, ValidationFailed
from vendii.core.logging import log
from vendii.core.outbox import audit

EMAIL_LOCALES = ("en", "sq", "it", "ar")
KIND = "news"
PAUSE_S = 0.6  # Resend takes about two requests a second


class Version(BaseModel):
    subject: str = Field(min_length=1, max_length=150)
    preheader: str = Field(default="", max_length=200)
    title: str = Field(default="", max_length=150)
    body: str = Field(min_length=1, max_length=8000)
    cta_label: str = Field(default="", max_length=40)


class Audience(BaseModel):
    account: Literal["all", "individual", "business"] = "all"
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")
    locales: list[str] = Field(default_factory=list, max_length=10)


class BroadcastIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    content: dict[str, Version]
    cta_url: str | None = Field(default=None, max_length=500)
    audience: Audience = Field(default_factory=Audience)

    @field_validator("content")
    @classmethod
    def _languages(cls, v: dict[str, Version]) -> dict[str, Version]:
        if not v or any(k not in EMAIL_LOCALES for k in v):
            raise ValueError(f"write at least one version, in: {', '.join(EMAIL_LOCALES)}")
        return v

    @field_validator("cta_url")
    @classmethod
    def _link(cls, v: str | None) -> str | None:
        v = (v or "").strip() or None
        if v and not (v.startswith("https://") or (v.startswith("/") and not v.startswith("//"))):
            raise ValueError("the button link must be https://… or a page of the site (/…)")
        return v


# --- who gets it ----------------------------------------------------------------------------------------------------

AUDIENCE_SQL = """
SELECT u.id, u.locale FROM identity.users u
 WHERE u.status = 'active' AND u.deleted_at IS NULL AND u.email IS NOT NULL AND u.email_verified_at IS NOT NULL
   AND EXISTS (SELECT 1 FROM notify.preferences p WHERE p.user_id = u.id AND p.kind = 'news' AND 'email' = ANY(p.channels))
   AND NOT EXISTS (SELECT 1 FROM notify.preferences p WHERE p.user_id = u.id AND p.kind = '*'
                   AND NOT ('email' = ANY(p.channels)))
   AND NOT EXISTS (SELECT 1 FROM notify.email_suppressions s WHERE s.email = u.email)
   AND (CAST(:country AS text) IS NULL OR u.country_code = CAST(:country AS text))
   AND (cardinality(CAST(:locales AS text[])) = 0 OR u.locale = ANY(CAST(:locales AS text[])))
   AND (CAST(:account AS text) = 'all'
        OR (CAST(:account AS text) = 'business' AND EXISTS (
              SELECT 1 FROM identity.organization_members m WHERE m.user_id = u.id AND m.removed_at IS NULL))
        OR (CAST(:account AS text) = 'individual' AND NOT EXISTS (
              SELECT 1 FROM identity.organization_members m WHERE m.user_id = u.id AND m.removed_at IS NULL)))
"""


def _audience_params(a: dict[str, Any]) -> dict[str, Any]:
    return {"country": a.get("country") or None, "locales": list(a.get("locales") or []),
            "account": a.get("account") or "all"}


async def audience_size(audience: Audience) -> int:
    async with db.read_only() as conn:
        return int(await db.fetch_val(conn, f"SELECT count(*) FROM ({AUDIENCE_SQL}) x",
                                      _audience_params(audience.model_dump())) or 0)


# --- the dashboard --------------------------------------------------------------------------------------------------

COLUMNS = ("id, name, content, cta_url, audience, status, total, sent, failed, skipped, created_at, updated_at, "
           "started_at, finished_at")


async def list_(ctx: RequestContext) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        return [dict(r) for r in await db.fetch_all(
            conn, f"SELECT {COLUMNS} FROM notify.broadcasts ORDER BY created_at DESC LIMIT 100")]


async def _one(conn: AsyncConnection, broadcast_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, f"SELECT {COLUMNS} FROM notify.broadcasts WHERE id = :id"
                                   f"{' FOR UPDATE' if lock else ''}", {"id": broadcast_id})
    if row is None:
        raise NotFound("announcement not found")
    return dict(row)


async def get(ctx: RequestContext, broadcast_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        return await _one(conn, broadcast_id)


def _jsonable(body: BroadcastIn) -> tuple[dict[str, Any], dict[str, Any]]:
    return ({k: v.model_dump() for k, v in body.content.items()}, body.audience.model_dump())


async def create(ctx: RequestContext, body: BroadcastIn) -> dict[str, Any]:
    content, audience = _jsonable(body)
    async with db.transaction(ctx) as conn:
        bid = await db.fetch_val(
            conn, "INSERT INTO notify.broadcasts (name, content, cta_url, audience, created_by) VALUES "
                  "(:n, CAST(:c AS jsonb), :u, CAST(:a AS jsonb), :by) RETURNING id",
            {"n": body.name, "c": db.jsonb(content), "u": body.cta_url, "a": db.jsonb(audience), "by": ctx.actor.user_id})
        await audit(conn, ctx, action="broadcast.create", target_type="broadcast", target_id=uuid.UUID(str(bid)))
        return await _one(conn, uuid.UUID(str(bid)))


async def update(ctx: RequestContext, broadcast_id: uuid.UUID, body: BroadcastIn) -> dict[str, Any]:
    content, audience = _jsonable(body)
    async with db.transaction(ctx) as conn:
        cur = await _one(conn, broadcast_id, lock=True)
        if cur["status"] != "draft":
            raise Conflict("only a draft can be changed", code="broadcast_not_draft")
        await db.execute(conn, "UPDATE notify.broadcasts SET name = :n, content = CAST(:c AS jsonb), cta_url = :u, "
                               "audience = CAST(:a AS jsonb) WHERE id = :id",
                         {"n": body.name, "c": db.jsonb(content), "u": body.cta_url, "a": db.jsonb(audience),
                          "id": broadcast_id})
        return await _one(conn, broadcast_id)


async def delete(ctx: RequestContext, broadcast_id: uuid.UUID) -> None:
    async with db.transaction(ctx) as conn:
        cur = await _one(conn, broadcast_id, lock=True)
        if cur["status"] != "draft":
            raise Conflict("only a draft can be deleted; cancel one that is sending", code="broadcast_not_draft")
        await db.execute(conn, "DELETE FROM notify.broadcasts WHERE id = :id", {"id": broadcast_id})


def _version(row: dict[str, Any], locale: str) -> tuple[str, dict[str, Any]]:
    """The reader's language if it was written, else English, else the first one written."""
    content = row["content"] or {}
    for lang in (locale, "en", *content.keys()):
        if lang in content:
            return lang, content[lang]
    raise ValidationFailed("this announcement has no text yet", code="broadcast_empty")


def _cta(settings: Any, row: dict[str, Any], lang: str) -> str | None:
    url = row.get("cta_url")
    if url and url.startswith("/"):
        return f"{settings.public_web_url.rstrip('/')}/{lang}{url}"
    return url


def render_for(settings: Any, row: dict[str, Any], locale: str, *, unsubscribe_url: str | None = None) -> Any:
    from vendii.modules.notify.templates import render_news

    lang, v = _version(row, locale)
    return render_news(lang, subject=v["subject"], title=v.get("title") or v["subject"], body=v["body"],
                       preheader=v.get("preheader") or "", cta_label=v.get("cta_label") or "",
                       cta_url=_cta(settings, row, lang), unsubscribe_url=unsubscribe_url)


async def preview(settings: Any, ctx: RequestContext, broadcast_id: uuid.UUID, locale: str) -> dict[str, Any]:
    row = await get(ctx, broadcast_id)
    mail = render_for(settings, row, locale, unsubscribe_url=f"{settings.public_web_url.rstrip('/')}/{locale}/unsubscribe")
    return {"subject": mail.subject, "html": mail.html, "text": mail.text}


async def send_test(settings: Any, ctx: RequestContext, broadcast_id: uuid.UUID, locale: str) -> dict[str, Any]:
    """To the staff member's own address only: the one safe way to see it in a real mail app before sending."""
    from vendii.modules.notify.channels import send_email

    row = await get(ctx, broadcast_id)
    async with db.read_only() as conn:
        me = await db.fetch_val(conn, "SELECT email::text FROM identity.users WHERE id = :u", {"u": ctx.actor.user_id})
    if not me:
        raise ValidationFailed("your account has no email address to send the test to", code="no_email")
    mail = render_for(settings, row, locale, unsubscribe_url=f"{settings.public_web_url.rstrip('/')}/{locale}/unsubscribe")
    await send_email(settings, to=me, subject=f"[TEST] {mail.subject}", html=mail.html, text=mail.text,
                     tags={"kind": "news_test"}, sender="news")
    return {"sent_to": me}


async def start(ctx: RequestContext, broadcast_id: uuid.UUID) -> dict[str, Any]:
    """Take the snapshot of who gets it and hand it to the worker."""
    async with db.transaction(ctx) as conn:
        cur = await _one(conn, broadcast_id, lock=True)
        if cur["status"] != "draft":
            raise Conflict("this announcement was already sent or cancelled", code="broadcast_not_draft")
        await db.execute(
            conn, f"INSERT INTO notify.broadcast_recipients (broadcast_id, user_id) SELECT :b, x.id FROM ({AUDIENCE_SQL}) x "
                  "ON CONFLICT DO NOTHING", {"b": broadcast_id, **_audience_params(cur["audience"] or {})})
        total = int(await db.fetch_val(conn, "SELECT count(*) FROM notify.broadcast_recipients WHERE broadcast_id = :b",
                                       {"b": broadcast_id}) or 0)
        await db.execute(conn, "UPDATE notify.broadcasts SET status = CASE WHEN :t > 0 THEN 'sending' ELSE 'sent' END, "
                               "total = :t, started_at = now(), finished_at = CASE WHEN :t > 0 THEN NULL ELSE now() END, "
                               "sent_by = :by WHERE id = :id", {"t": total, "by": ctx.actor.user_id, "id": broadcast_id})
        await audit(conn, ctx, action="broadcast.send", target_type="broadcast", target_id=broadcast_id,
                    after={"recipients": total})
        return await _one(conn, broadcast_id)


async def cancel(ctx: RequestContext, broadcast_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        cur = await _one(conn, broadcast_id, lock=True)
        if cur["status"] != "sending":
            raise Conflict("only an announcement that is sending can be stopped", code="broadcast_not_sending")
        skipped = await db.execute(conn, "UPDATE notify.broadcast_recipients SET status = 'skipped' "
                                         "WHERE broadcast_id = :b AND status = 'queued'", {"b": broadcast_id})
        await db.execute(conn, "UPDATE notify.broadcasts SET status = 'cancelled', finished_at = now(), "
                               "skipped = skipped + :n WHERE id = :id", {"n": skipped or 0, "id": broadcast_id})
        await audit(conn, ctx, action="broadcast.cancel", target_type="broadcast", target_id=broadcast_id)
        return await _one(conn, broadcast_id)


# --- the worker -----------------------------------------------------------------------------------------------------

async def tick(conn: AsyncConnection) -> int:
    """Send the next batch of the oldest announcement that is sending. Returns how many went out."""
    from vendii.config import get_settings
    from vendii.core.platform_settings import setting_int
    from vendii.modules.notify import prefs
    from vendii.modules.notify.channels import ChannelUnavailable, send_email

    settings = get_settings()
    row = await db.fetch_one(conn, f"SELECT {COLUMNS} FROM notify.broadcasts WHERE status = 'sending' "
                                   "ORDER BY started_at LIMIT 1 FOR UPDATE SKIP LOCKED")
    if row is None:
        return 0
    row = dict(row)
    batch = await setting_int(conn, "notify.news_batch", 50, lo=1, hi=500)
    people = await db.fetch_all(
        conn, "SELECT r.user_id, u.email::text AS email, u.locale FROM notify.broadcast_recipients r "
              "JOIN identity.users u ON u.id = r.user_id WHERE r.broadcast_id = :b AND r.status = 'queued' "
              "ORDER BY r.user_id LIMIT :n FOR UPDATE OF r SKIP LOCKED", {"b": row["id"], "n": batch})
    web, api = settings.public_web_url.rstrip("/"), settings.public_api_url.rstrip("/")
    sent = failed = skipped = 0
    for p in people:
        status = "sent"
        # Asked again at send time: someone may have turned news off since the snapshot.
        if not p["email"] or not await prefs.wants_email(conn, p["user_id"], KIND):
            status = "skipped"
        else:
            tok = prefs.token(settings, p["user_id"], KIND)
            mail = render_for(settings, row, p["locale"], unsubscribe_url=f"{web}/{p['locale']}/unsubscribe?t={tok}")
            try:
                await send_email(settings, to=p["email"], subject=mail.subject, html=mail.html, text=mail.text,
                                 tags={"kind": KIND}, sender="news", idempotency_key=f"news-{row['id']}-{p['user_id']}",
                                 unsubscribe_url=f"{api}/v1/email/unsubscribe?t={tok}")
            except ChannelUnavailable as exc:
                log.warning("news_send_failed", broadcast=str(row["id"]), error=str(exc)[:200])
                status = "failed"
            await asyncio.sleep(PAUSE_S)
        sent, failed, skipped = sent + (status == "sent"), failed + (status == "failed"), skipped + (status == "skipped")
        await db.execute(conn, "UPDATE notify.broadcast_recipients SET status = :s, sent_at = now() "
                               "WHERE broadcast_id = :b AND user_id = :u", {"s": status, "b": row["id"], "u": p["user_id"]})
    left = await db.fetch_val(conn, "SELECT count(*) FROM notify.broadcast_recipients WHERE broadcast_id = :b "
                                    "AND status = 'queued'", {"b": row["id"]})
    await db.execute(conn, "UPDATE notify.broadcasts SET sent = sent + :s, failed = failed + :f, skipped = skipped + :k, "
                           "status = CASE WHEN :left = 0 THEN 'sent' ELSE status END, "
                           "finished_at = CASE WHEN :left = 0 THEN now() ELSE finished_at END WHERE id = :id",
                     {"s": sent, "f": failed, "k": skipped, "left": int(left or 0), "id": row["id"]})
    return sent
