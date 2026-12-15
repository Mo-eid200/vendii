"""Team inbox endpoints: Resend's receiving webhook, and the dashboard's read / answer / compose."""

from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from vendii.core.context import RequestContext
from vendii.core.deps import SettingsDep
from vendii.core.errors import Forbidden
from vendii.core.logging import log
from vendii.modules.admin.router import Staff
from vendii.modules.inbox import service

router = APIRouter(tags=["inbox"])


def _need(ctx: RequestContext, permission: str) -> None:
    if not ctx.actor.has_staff(permission):
        raise Forbidden("the inbox needs the inbox permission", code="staff_permission", details={"permission": permission})


@router.post("/v1/integrations/resend/inbound", include_in_schema=False)
async def inbound(request: Request, settings: SettingsDep) -> dict[str, str]:
    """Resend's email.received webhook (Svix-signed). Always answers 200 for a good signature so Resend doesn't retry
    a message we chose to skip; a bad signature gets 401."""
    body = await request.body()
    try:
        service.verify(body, dict(request.headers), settings.resend_webhook_secret.get_secret_value())
    except service.WebhookRejected as e:
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail=str(e)) from e
    event = json.loads(body or b"{}")
    try:
        # The same webhook carries delivery news about what we sent (delivered, bounced, complained…).
        from vendii.modules.notify.email_log import delivery_event

        if await delivery_event(event):
            return {"status": "tracked"}
    except Exception as e:
        log.error("email_delivery_event_failed", reason=str(e)[:300])
        return {"status": "error"}
    try:
        tid = await service.ingest(settings, event)
    except Exception as e:  # never make Resend retry forever on our bug: log it
        log.error("inbox_ingest_failed", reason=str(e)[:300])
        return {"status": "error"}
    return {"status": "filed" if tid else "skipped"}


class ReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=20000)
    close: bool = False
    cc: list[str] = Field(default_factory=list, max_length=10)


class ComposeIn(BaseModel):
    mailbox: str = Field(max_length=200)
    to: str = Field(max_length=300)
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)


class UpdateIn(BaseModel):
    status: str | None = Field(default=None, max_length=10)
    unread: bool | None = None
    mailbox: str | None = Field(default=None, max_length=200)


@router.get("/v1/admin/inbox/mailboxes")
async def boxes(ctx: Staff) -> list[dict[str, Any]]:
    _need(ctx, "inbox.read")
    return await service.mailboxes()


@router.get("/v1/admin/inbox")
async def list_threads(ctx: Staff, mailbox: str | None = Query(default=None, max_length=200),
                       status: str | None = Query(default=None, max_length=10),
                       q: str | None = Query(default=None, max_length=200)) -> list[dict[str, Any]]:
    _need(ctx, "inbox.read")
    return await service.threads(mailbox, status, q)


@router.get("/v1/admin/inbox/{thread_id}")
async def one(thread_id: uuid.UUID, ctx: Staff) -> dict[str, Any]:
    _need(ctx, "inbox.read")
    return await service.thread(ctx, thread_id, mark_read=True)


@router.post("/v1/admin/inbox/{thread_id}/reply")
async def reply(thread_id: uuid.UUID, body: ReplyIn, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    _need(ctx, "inbox.write")
    return await service.reply(settings, ctx, thread_id, body.body, body.close, body.cc)


@router.post("/v1/admin/inbox/compose")
async def compose(body: ComposeIn, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    _need(ctx, "inbox.write")
    return await service.compose(settings, ctx, body.mailbox, body.to, body.subject, body.body)


@router.patch("/v1/admin/inbox/{thread_id}")
async def update(thread_id: uuid.UUID, body: UpdateIn, ctx: Staff) -> dict[str, Any]:
    _need(ctx, "inbox.write")
    return await service.update(ctx, thread_id, body.status, body.unread, body.mailbox)


@router.get("/v1/admin/inbox/messages/{message_id}/attachments/{attachment_id}")
async def attachment(message_id: uuid.UUID, attachment_id: str, ctx: Staff, settings: SettingsDep) -> dict[str, str]:
    """A short-lived download link from Resend (the dashboard opens it in a new tab)."""
    _need(ctx, "inbox.read")
    return {"url": await service.attachment_url(settings, message_id, attachment_id[:200])}
