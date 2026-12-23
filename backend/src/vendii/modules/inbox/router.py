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
    # "me", a staff member's user id, or null for nobody. Leave it out to keep whoever has it.
    assignee: str | None = Field(default=None, max_length=40)


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class SavedReplyIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=20000)
    mailbox: str | None = Field(default=None, max_length=200)


@router.get("/v1/admin/inbox/mailboxes")
async def boxes(ctx: Staff) -> list[dict[str, Any]]:
    _need(ctx, "inbox.read")
    return await service.mailboxes()


@router.get("/v1/admin/inbox")
async def list_threads(ctx: Staff, mailbox: str | None = Query(default=None, max_length=200),
                       status: str | None = Query(default=None, max_length=10),
                       q: str | None = Query(default=None, max_length=200),
                       assignee: str | None = Query(default=None, max_length=10)) -> list[dict[str, Any]]:
    _need(ctx, "inbox.read")
    return await service.threads(mailbox, status, q, assignee=assignee, me=ctx.actor.user_id)


@router.get("/v1/admin/inbox/counts")
async def counts(ctx: Staff) -> dict[str, int]:
    _need(ctx, "inbox.read")
    return await service.counts(ctx.actor.user_id)


@router.get("/v1/admin/inbox/people")
async def people(ctx: Staff) -> list[dict[str, Any]]:
    _need(ctx, "inbox.read")
    return await service.people()


@router.get("/v1/admin/inbox/replies")
async def saved_replies(ctx: Staff, mailbox: str | None = Query(default=None, max_length=200)) -> list[dict[str, Any]]:
    _need(ctx, "inbox.read")
    return await service.saved_replies(mailbox)


@router.post("/v1/admin/inbox/replies")
async def create_saved_reply(body: SavedReplyIn, ctx: Staff) -> dict[str, Any]:
    _need(ctx, "inbox.write")
    return await service.save_reply(ctx, body.title, body.body, body.mailbox)


@router.put("/v1/admin/inbox/replies/{reply_id}")
async def update_saved_reply(reply_id: uuid.UUID, body: SavedReplyIn, ctx: Staff) -> dict[str, Any]:
    _need(ctx, "inbox.write")
    return await service.save_reply(ctx, body.title, body.body, body.mailbox, reply_id)


@router.delete("/v1/admin/inbox/replies/{reply_id}")
async def delete_saved_reply(reply_id: uuid.UUID, ctx: Staff) -> dict[str, bool]:
    _need(ctx, "inbox.write")
    return await service.delete_reply(ctx, reply_id)


@router.delete("/v1/admin/inbox/notes/{note_id}")
async def delete_note(note_id: uuid.UUID, ctx: Staff) -> dict[str, bool]:
    _need(ctx, "inbox.write")
    return await service.delete_note(ctx, note_id)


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
    assignee = body.assignee if "assignee" in body.model_fields_set else service.UNSET
    return await service.update(ctx, thread_id, body.status, body.unread, body.mailbox, assignee)


@router.post("/v1/admin/inbox/{thread_id}/notes")
async def add_note(thread_id: uuid.UUID, body: NoteIn, ctx: Staff) -> list[dict[str, Any]]:
    _need(ctx, "inbox.write")
    return await service.add_note(ctx, thread_id, body.body)


@router.get("/v1/admin/inbox/messages/{message_id}/attachments/{attachment_id}")
async def attachment(message_id: uuid.UUID, attachment_id: str, ctx: Staff, settings: SettingsDep) -> dict[str, str]:
    """A short-lived download link from Resend (the dashboard opens it in a new tab)."""
    _need(ctx, "inbox.read")
    return {"url": await service.attachment_url(settings, message_id, attachment_id[:200])}
