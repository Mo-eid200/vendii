"""VENDII Messenger: listing conversations, messages, read state, safety flags."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Forbidden, NotFound, ValidationFailed
from vendii.core.ids import uuid7
from vendii.core.outbox import emit
from vendii.modules.messaging.risk import flags_for

MAX_BODY = 4000


class StartIn(BaseModel):
    listing_id: uuid.UUID
    body: str = Field(min_length=1, max_length=MAX_BODY)
    client_message_id: str = Field(min_length=8, max_length=64)


class SendIn(BaseModel):
    kind: Literal["text", "image", "document", "location", "listing_card"] = "text"
    body: str | None = Field(default=None, max_length=MAX_BODY)
    payload: dict[str, Any] = Field(default_factory=dict)
    attachment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    reply_to_id: uuid.UUID | None = None
    client_message_id: str = Field(min_length=8, max_length=64)


async def _participant(conn: AsyncConnection, conversation_id: uuid.UUID, account_id: uuid.UUID) -> dict[str, Any]:
    p = await db.fetch_one(conn, "SELECT * FROM messaging.participants WHERE conversation_id = :c AND account_id = :a "
                                 "AND left_at IS NULL", {"c": conversation_id, "a": account_id})
    if p is None:
        raise NotFound("conversation not found")
    return p


async def start_listing_conversation(ctx: RequestContext, body: StartIn) -> dict[str, Any]:
    buyer = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        listing = await db.fetch_one(
            conn, "SELECT id, account_id, managed_by_account_id, status, contact_options, title FROM listing.listings "
                  "WHERE id = :id AND deleted_at IS NULL", {"id": body.listing_id})
        if listing is None or listing["status"] not in {"active", "reserved", "under_offer"}:
            raise NotFound("listing not found")
        if not listing["contact_options"].get("chat", True):
            raise Forbidden("the seller does not take messages for this listing", code="chat_disabled")
        seller = listing["account_id"]
        if buyer in {seller, listing["managed_by_account_id"]}:
            raise ValidationFailed("this is your own listing", code="own_listing")
        if await db.fetch_val(conn, "SELECT 1 FROM identity.blocks WHERE (blocker_account_id = :s AND blocked_account_id = :b) "
                                    "OR (blocker_account_id = :b AND blocked_account_id = :s)", {"s": seller, "b": buyer}):
            raise Forbidden("you cannot message this seller", code="blocked")
        # One conversation per buyer per listing: lock on the listing row's key to avoid racing duplicates.
        await db.execute(conn, "SELECT pg_advisory_xact_lock(hashtextextended(CAST(:k AS text), 0))",
                         {"k": f"conv:{body.listing_id}:{buyer}"})
        conv_id = await db.fetch_val(
            conn, "SELECT c.id FROM messaging.conversations c JOIN messaging.participants p ON p.conversation_id = c.id "
                  "WHERE c.listing_id = :l AND c.kind = 'listing' AND p.account_id = :b AND p.role = 'buyer'",
            {"l": body.listing_id, "b": buyer})
        if conv_id is None:
            conv_id = uuid7()
            await db.execute(conn, "INSERT INTO messaging.conversations (id, kind, listing_id, title, created_by_account_id) "
                                   "VALUES (:id, 'listing', :l, :t, :b)",
                             {"id": conv_id, "l": body.listing_id, "t": listing["title"][:120], "b": buyer})
            members = [(buyer, "buyer"), (seller, "seller")]
            if listing["managed_by_account_id"]:
                members.append((listing["managed_by_account_id"], "broker"))
            for acc, role in members:
                await db.execute(conn, "INSERT INTO messaging.participants (conversation_id, account_id, role, preferred_locale) "
                                       "VALUES (:c, :a, :r, (SELECT u.locale FROM identity.accounts a "
                                       "LEFT JOIN identity.users u ON u.id = a.user_id WHERE a.id = :a))",
                                 {"c": conv_id, "a": acc, "r": role})
            await db.execute(conn, "UPDATE listing.stats SET conversations = conversations + 1, updated_at = now() "
                                   "WHERE listing_id = :l", {"l": body.listing_id})
            await emit(conn, ctx, event_type="conversation.started", aggregate_type="conversation", aggregate_id=conv_id,
                       payload={"listing_id": str(body.listing_id), "seller_account_id": str(seller)})
        msg = await _insert_message(conn, ctx, conv_id, SendIn(body=body.body, client_message_id=body.client_message_id))
    return {"conversation_id": conv_id, "message": msg}


async def send(ctx: RequestContext, conversation_id: uuid.UUID, body: SendIn) -> dict[str, Any]:
    account = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        await _participant(conn, conversation_id, account)
        return await _insert_message(conn, ctx, conversation_id, body)


async def _insert_message(conn: AsyncConnection, ctx: RequestContext, conversation_id: uuid.UUID,
                          body: SendIn) -> dict[str, Any]:
    account = ctx.actor.require_account()
    existing = await db.fetch_one(conn, "SELECT * FROM messaging.messages WHERE conversation_id = :c "
                                        "AND client_message_id = :cm", {"c": conversation_id, "cm": body.client_message_id})
    if existing:
        return _msg_out(existing)  # offline-queue retry: same message, no duplicate
    if body.kind == "text" and not (body.body and body.body.strip()):
        raise ValidationFailed("message is empty", code="empty_message")
    text = body.body.strip() if body.body else None
    # Flags never alter or block the message; the recipient sees a safety tip and trust gets a signal.
    flags = flags_for(text)
    if body.attachment_ids:
        owned = await db.fetch_val(conn, "SELECT count(*) FROM media.assets WHERE id = ANY(:ids) AND owner_account_id = :a",
                                   {"ids": body.attachment_ids, "a": account})
        if owned != len(set(body.attachment_ids)):
            raise ValidationFailed("attachments must be your own uploads", code="bad_attachment")
    msg_id = uuid7()
    row = await db.fetch_one(
        conn,
        "INSERT INTO messaging.messages (id, conversation_id, sender_account_id, sender_user_id, sent_by, kind, body, "
        "payload, reply_to_id, client_message_id, risk_flags) VALUES (:id, :c, :a, :u, :by, :k, :b, CAST(:p AS jsonb), "
        ":r, :cm, :f) RETURNING *",
        {"id": msg_id, "c": conversation_id, "a": account, "u": ctx.actor.user_id,
         "by": "agent" if ctx.actor.kind == "agent" else "human", "k": body.kind, "b": text,
         "p": db.jsonb(body.payload), "r": body.reply_to_id, "cm": body.client_message_id, "f": flags})
    for pos, aid in enumerate(body.attachment_ids):
        await db.execute(conn, "INSERT INTO messaging.message_attachments (message_id, asset_id, position) "
                               "VALUES (:m, :a, :p)", {"m": msg_id, "a": aid, "p": pos})
    preview = (text or f"[{body.kind}]")[:140]
    await db.execute(conn, "UPDATE messaging.conversations SET last_message_at = now(), last_message_preview = :p "
                           "WHERE id = :c", {"p": preview, "c": conversation_id})
    await db.execute(conn, "UPDATE messaging.participants SET unread_count = unread_count + 1 "
                           "WHERE conversation_id = :c AND account_id <> :a AND left_at IS NULL",
                     {"c": conversation_id, "a": account})
    await db.execute(conn, "UPDATE messaging.participants SET last_read_message_id = :m, last_read_at = now(), "
                           "unread_count = 0 WHERE conversation_id = :c AND account_id = :a",
                     {"m": msg_id, "c": conversation_id, "a": account})
    for flag in flags:
        if flag in {"off_platform_payment", "phishing_link", "shipping_scam_pattern"}:
            await db.execute(conn, "INSERT INTO trust.signals (subject_type, subject_id, signal_key, polarity, source, evidence) "
                                   "VALUES ('account', :a, :k, 'negative', 'system', CAST(:e AS jsonb))",
                             {"a": account, "k": f"message_{flag}", "e": db.jsonb({"message_id": str(msg_id)})})
    await emit(conn, ctx, event_type="message.created", aggregate_type="conversation", aggregate_id=conversation_id,
               payload={"message_id": str(msg_id), "kind": body.kind, "risk_flags": flags})
    assert row is not None
    return _msg_out(row)


def _msg_out(r: dict[str, Any]) -> dict[str, Any]:
    return {k: r[k] for k in ("id", "conversation_id", "sender_account_id", "sent_by", "kind", "body", "body_locale",
                              "payload", "reply_to_id", "client_message_id", "risk_flags", "edited_at", "created_at")} | (
        {"body": None, "deleted": True} if r.get("deleted_at") else {})


async def inbox(ctx: RequestContext, before: datetime | None, limit: int) -> list[dict[str, Any]]:
    account = ctx.actor.require_account()
    async with db.read_only() as conn:
        return await db.fetch_all(
            conn,
            """
            SELECT c.id, c.kind, c.listing_id, c.title, c.last_message_at, c.last_message_preview,
                   p.unread_count, p.pinned, p.muted_until, p.role,
                   l.public_code AS listing_code,
                   (SELECT jsonb_agg(jsonb_build_object('account_id', a.id, 'name', a.display_name, 'role', op.role))
                      FROM messaging.participants op JOIN identity.accounts a ON a.id = op.account_id
                     WHERE op.conversation_id = c.id AND op.account_id <> :a AND op.left_at IS NULL) AS others
              FROM messaging.participants p
              JOIN messaging.conversations c ON c.id = p.conversation_id
              LEFT JOIN listing.listings l ON l.id = c.listing_id
             WHERE p.account_id = :a AND p.left_at IS NULL AND NOT c.is_archived
               AND (CAST(:before AS timestamptz) IS NULL OR c.last_message_at < :before)
             ORDER BY p.pinned DESC, c.last_message_at DESC NULLS LAST
             LIMIT :lim
            """,
            {"a": account, "before": before, "lim": limit})


async def history(ctx: RequestContext, conversation_id: uuid.UUID, before: uuid.UUID | None, limit: int) -> dict[str, Any]:
    account = ctx.actor.require_account()
    async with db.read_only() as conn:
        me = await _participant(conn, conversation_id, account)
        rows = await db.fetch_all(
            conn,
            "SELECT m.*, t.text AS translation FROM messaging.messages m "
            "LEFT JOIN messaging.message_translations t ON t.message_id = m.id AND t.locale = :loc "
            "WHERE m.conversation_id = :c AND (CAST(:before AS uuid) IS NULL OR m.id < :before) "
            "ORDER BY m.id DESC LIMIT :lim",
            {"c": conversation_id, "before": before, "lim": limit + 1,
             "loc": me["preferred_locale"] or ctx.actor.locale})
    items = [{**_msg_out(r), "translation": r["translation"] if me["auto_translate"] else None} for r in rows[:limit]]
    return {"items": items, "next_before": str(rows[limit - 1]["id"]) if len(rows) > limit else None}


async def mark_read(ctx: RequestContext, conversation_id: uuid.UUID, message_id: uuid.UUID) -> None:
    account = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        await _participant(conn, conversation_id, account)
        await db.execute(
            conn,
            "UPDATE messaging.participants SET last_read_message_id = :m, last_read_at = now(), "
            "unread_count = (SELECT count(*) FROM messaging.messages WHERE conversation_id = :c AND id > :m "
            "                AND sender_account_id IS DISTINCT FROM :a) "
            "WHERE conversation_id = :c AND account_id = :a AND (last_read_message_id IS NULL OR last_read_message_id < :m)",
            {"m": message_id, "c": conversation_id, "a": account})
        await emit(conn, ctx, event_type="conversation.read", aggregate_type="conversation",
                   aggregate_id=conversation_id, payload={"message_id": str(message_id), "account_id": str(account)})
