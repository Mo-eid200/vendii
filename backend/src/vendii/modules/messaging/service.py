"""VENDII Messenger: listing conversations, messages, read state, safety flags."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings, get_settings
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
    kind: Literal["text", "image", "voice", "document", "location", "listing_card"] = "text"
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


# A chat about a listing closes when the listing ends (sold, rented, ended, refused or removed): the history stays,
# nobody can write. Chats that still have work to do stay open: a deal VENDII is still handling (its Deal Room),
# a job's applicants (hiring goes on after the job ad ends), and a guest or tenant whose stay or lease was agreed.
CLOSED_LISTING_CHAT_SQL = """
SELECT CASE WHEN l.deleted_at IS NOT NULL THEN 'removed' ELSE l.status END AS reason
  FROM messaging.conversations c JOIN listing.listings l ON l.id = c.listing_id
 WHERE c.id = :c AND c.kind = 'listing' AND l.sector_key IS DISTINCT FROM 'jobs'
   AND (l.deleted_at IS NOT NULL OR l.status IN ('sold','rented','archived','expired','rejected'))
   AND NOT EXISTS (SELECT 1 FROM deal.deals d WHERE d.conversation_id = c.id
                    AND (d.outcome IS NULL OR d.outcome = 'disputed'))
   AND NOT EXISTS (SELECT 1 FROM messaging.participants bp WHERE bp.conversation_id = c.id AND bp.role = 'buyer' AND (
         EXISTS (SELECT 1 FROM listing.stay_bookings b WHERE b.listing_id = l.id AND b.guest_account_id = bp.account_id
                  AND b.status IN ('accepted','completed'))
         OR EXISTS (SELECT 1 FROM listing.rental_applications ra WHERE ra.listing_id = l.id
                     AND ra.applicant_account_id = bp.account_id AND ra.status IN ('approved','agreed'))))
"""


async def closed_reason(conn: AsyncConnection, conversation_id: uuid.UUID) -> str | None:
    """Why this chat no longer takes messages, or None while it is open."""
    reason: str | None = await db.fetch_val(conn, CLOSED_LISTING_CHAT_SQL, {"c": conversation_id})
    return reason


async def send(ctx: RequestContext, conversation_id: uuid.UUID, body: SendIn) -> dict[str, Any]:
    account = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        await _participant(conn, conversation_id, account)
        reason = await closed_reason(conn, conversation_id)
        if reason:
            raise Forbidden("this listing has ended, so its chat is closed", code="listing_chat_closed",
                            details={"reason": reason})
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
    if body.kind in {"image", "voice", "document"} and not body.attachment_ids:
        raise ValidationFailed("attach the file first", code="attachment_required")
    if body.kind == "location" and not _valid_point(body.payload):
        raise ValidationFailed("send a latitude and longitude", code="bad_location")
    text = body.body.strip() if body.body else None
    # Flags never alter or block the message; the recipient sees a safety tip and trust gets a signal.
    flags = flags_for(text)
    if body.attachment_ids:
        # Your own uploads only, finished and not refused by the photo checks.
        owned = await db.fetch_val(conn, "SELECT count(*) FROM media.assets WHERE id = ANY(:ids) AND owner_account_id = :a "
                                         "AND status IN ('processing', 'ready')",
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
    icon = PREVIEW_ICON.get(body.kind, "")
    preview = (f"{icon} {text}" if icon and text else text or icon or f"[{body.kind}]")[:140]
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


PREVIEW_ICON = {"image": "📷", "voice": "🎤", "document": "📄", "location": "📍", "listing_card": "🏷️"}


def _valid_point(p: dict[str, Any]) -> bool:
    try:
        lat, lng = float(p["lat"]), float(p["lng"])
    except (KeyError, TypeError, ValueError):
        return False
    return -90 <= lat <= 90 and -180 <= lng <= 180


async def _attachments(conn: AsyncConnection, settings: Settings, message_ids: list[uuid.UUID]) -> dict[str, list[dict[str, Any]]]:
    """Files on each message: photos with their sizes, voice notes and documents with a download URL.
    Callers have already checked the reader is in the conversation. Chat files are private: each link is signed and
    expires, so a forwarded link stops working. Older public files keep their public links."""
    from vendii.modules.media.service import public_url, signed_url

    if not message_ids:
        return {}
    rows = await db.fetch_all(
        conn,
        "SELECT ma.message_id, ma.position, a.id, a.kind, a.mime_type, a.bytes, a.width, a.height, a.duration_ms, a.status, "
        "a.storage_key, a.is_private, "
        "(SELECT jsonb_object_agg(v.variant, v.storage_key) FROM media.variants v WHERE v.asset_id = a.id) AS variants "
        "FROM messaging.message_attachments ma JOIN media.assets a ON a.id = ma.asset_id "
        "WHERE ma.message_id = ANY(:ids) ORDER BY ma.message_id, ma.position",
        {"ids": message_ids},
    )
    def link(key: str) -> str:  # only the public/ path is readable from the bucket; anything else is signed
        return public_url(settings, key) if key.startswith("public/") else signed_url(settings, key)

    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        variants = {k: link(v) for k, v in (r["variants"] or {}).items()}
        # Photos are shown from their processed copies; the original (with EXIF) is only linked for voice notes
        # and documents, which have no processed copy.
        url = link(r["storage_key"]) if r["kind"] != "image" and r["status"] == "ready" else None
        out.setdefault(str(r["message_id"]), []).append({
            "id": r["id"], "kind": r["kind"], "mime_type": r["mime_type"], "bytes": r["bytes"], "width": r["width"],
            "height": r["height"], "duration_ms": r["duration_ms"], "status": r["status"],
            "url": url, "variants": variants,
        })
    return out


def _msg_out(r: dict[str, Any]) -> dict[str, Any]:
    return {k: r[k] for k in ("id", "conversation_id", "sender_account_id", "sent_by", "kind", "body", "body_locale",
                              "payload", "reply_to_id", "client_message_id", "risk_flags", "edited_at", "created_at")} | (
        {"body": None, "deleted": True} if r.get("deleted_at") else {})


InboxFilter = Literal["all", "unread", "agent", "pinned", "archived", "listings", "deals"]

INBOX_SQL = """
SELECT c.id, c.kind, c.listing_id, c.title, c.last_message_at, c.last_message_preview,
       p.unread_count, p.pinned, p.muted_until, p.role, p.archived,
       l.public_code AS listing_code,
       (SELECT d.card->'cover' FROM search.listing_documents d WHERE d.listing_id = c.listing_id) AS cover,
       lm.id AS last_message_id, lm.sender_account_id AS last_sender_account_id, lm.sent_by AS last_sent_by,
       (SELECT jsonb_agg(jsonb_build_object('account_id', a.id, 'name', a.display_name, 'role', op.role,
                                            'handle', a.handle, 'kind', a.kind,
                                            'picture', coalesce((SELECT o.logo_media_id FROM identity.organizations o WHERE o.id = a.organization_id), a.avatar_media_id))
                         ORDER BY op.joined_at)
          FROM messaging.participants op JOIN identity.accounts a ON a.id = op.account_id
         WHERE op.conversation_id = c.id AND op.account_id <> :a AND op.left_at IS NULL) AS others,
       (SELECT max(op.last_read_message_id::text) FROM messaging.participants op
         WHERE op.conversation_id = c.id AND op.account_id <> :a) AS peer_read_id,
       (SELECT max(op.last_delivered_message_id::text) FROM messaging.participants op
         WHERE op.conversation_id = c.id AND op.account_id <> :a) AS peer_delivered_id,
       EXISTS (SELECT 1 FROM messaging.agent_sessions s WHERE s.conversation_id = c.id AND s.status = 'running') AS agents_talking
  FROM messaging.participants p
  JOIN messaging.conversations c ON c.id = p.conversation_id
  LEFT JOIN listing.listings l ON l.id = c.listing_id
  LEFT JOIN LATERAL (SELECT id, sender_account_id, sent_by FROM messaging.messages m
                      WHERE m.conversation_id = c.id AND m.deleted_at IS NULL
                      ORDER BY m.created_at DESC, m.id DESC LIMIT 1) lm ON true
"""


async def _receipts_on(conn: AsyncConnection, ids: list[uuid.UUID]) -> dict[str, bool]:
    from vendii.modules.messaging.presence import prefs

    return {k: v["read_receipts"] for k, v in (await prefs(conn, ids)).items()}


async def inbox(ctx: RequestContext, before: datetime | None, limit: int, flt: InboxFilter = "all",
                q: str | None = None) -> list[dict[str, Any]]:
    """Your conversations, newest first, with what the list needs: who, last message, unread, seen ticks."""
    account = ctx.actor.require_account()
    where = ["p.account_id = :a", "p.left_at IS NULL", "NOT c.is_archived",
             "(CAST(:before AS timestamptz) IS NULL OR c.last_message_at < :before)"]
    where.append("p.archived" if flt == "archived" else "NOT p.archived")
    where += {"unread": ["p.unread_count > 0"], "pinned": ["p.pinned"], "listings": ["c.kind = 'listing'"],
              "deals": ["EXISTS (SELECT 1 FROM negotiation.negotiations n WHERE n.conversation_id = c.id)"],
              "agent": ["EXISTS (SELECT 1 FROM messaging.messages m WHERE m.conversation_id = c.id AND m.sent_by = 'agent')"],
              }.get(flt, [])
    params: dict[str, Any] = {"a": account, "before": before, "lim": limit}
    if q and q.strip():
        params["q"] = q.strip()[:100]
        params["like"] = "%" + params["q"].replace("%", "").replace("_", "") + "%"
        where.append(
            "(c.title ILIKE :like OR l.public_code ILIKE :like OR EXISTS (SELECT 1 FROM messaging.participants op "
            "JOIN identity.accounts a ON a.id = op.account_id WHERE op.conversation_id = c.id AND op.account_id <> :a "
            "AND a.display_name ILIKE :like) OR EXISTS (SELECT 1 FROM messaging.messages m WHERE m.conversation_id = c.id "
            "AND m.deleted_at IS NULL AND to_tsvector('simple', core.immutable_unaccent(coalesce(m.body, ''))) "
            "@@ plainto_tsquery('simple', core.immutable_unaccent(:q))))")
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, INBOX_SQL + " WHERE " + " AND ".join(where)
                                  + " ORDER BY p.pinned DESC, c.last_message_at DESC NULLS LAST LIMIT :lim", params)
        peers = {o["account_id"] for r in rows for o in (r["others"] or [])}
        receipts = await _receipts_on(conn, [account, *[uuid.UUID(x) for x in peers]])
        from vendii.modules.profiles.service import picture_urls

        pics = await picture_urls(conn, [o.get("picture") for r in rows for o in (r["others"] or [])])
    for r in rows:
        for o in r["others"] or []:
            o["picture"] = pics.get(str(o.get("picture"))) if o.get("picture") else None
    mine_on = receipts.get(str(account), True)
    for r in rows:
        # Seen ticks only when both you and the other side share read receipts.
        if not mine_on or not all(receipts.get(o["account_id"], True) for o in (r["others"] or [])):
            r["peer_read_id"] = None
    return rows


async def search_messages(ctx: RequestContext, q: str, limit: int = 30) -> list[dict[str, Any]]:
    account = ctx.actor.require_account()
    q = q.strip()[:100]
    if len(q) < 2:
        return []
    async with db.read_only() as conn:
        return await db.fetch_all(
            conn,
            "SELECT m.id, m.conversation_id, m.sender_account_id, m.sent_by, m.created_at, c.title, "
            "ts_headline('simple', m.body, plainto_tsquery('simple', core.immutable_unaccent(:q)), "
            "'MaxWords=18, MinWords=6, StartSel=<<, StopSel=>>') AS snippet "
            "FROM messaging.messages m JOIN messaging.participants p ON p.conversation_id = m.conversation_id "
            "JOIN messaging.conversations c ON c.id = m.conversation_id "
            "WHERE p.account_id = :a AND p.left_at IS NULL AND m.deleted_at IS NULL "
            "AND to_tsvector('simple', core.immutable_unaccent(coalesce(m.body, ''))) "
            "@@ plainto_tsquery('simple', core.immutable_unaccent(:q)) ORDER BY m.created_at DESC LIMIT :l",
            {"a": account, "q": q, "l": limit})


class ConversationPatch(BaseModel):
    pinned: bool | None = None
    archived: bool | None = None
    muted_until: datetime | None = None
    unmute: bool = False


async def update_conversation(ctx: RequestContext, conversation_id: uuid.UUID, body: ConversationPatch) -> dict[str, Any]:
    account = ctx.actor.require_account()
    sets = {k: v for k, v in body.model_dump(exclude={"unmute"}).items() if v is not None}
    if body.unmute:
        sets["muted_until"] = None
    async with db.transaction(ctx) as conn:
        await _participant(conn, conversation_id, account)
        if sets:
            await db.execute(conn, "UPDATE messaging.participants SET " + ", ".join(f"{k} = :{k}" for k in sets)
                             + " WHERE conversation_id = :c AND account_id = :a", {**sets, "c": conversation_id, "a": account})
        return await db.fetch_one(conn, "SELECT pinned, archived, muted_until FROM messaging.participants "  # type: ignore[return-value]
                                        "WHERE conversation_id = :c AND account_id = :a", {"c": conversation_id, "a": account})


async def mark_delivered(conn: AsyncConnection, conversation_id: uuid.UUID, account_id: uuid.UUID,
                         message_id: uuid.UUID) -> bool:
    """Moves the delivered pointer forward only. Returns True when it moved (so the sender can be told)."""
    moved = await db.fetch_val(
        conn, "UPDATE messaging.participants SET last_delivered_message_id = :m WHERE conversation_id = :c "
              "AND account_id = :a AND left_at IS NULL AND (last_delivered_message_id IS NULL OR last_delivered_message_id < :m) "
              "AND EXISTS (SELECT 1 FROM messaging.messages WHERE id = :m AND conversation_id = :c) RETURNING 1",
        {"m": message_id, "c": conversation_id, "a": account_id})
    return bool(moved)


async def history(ctx: RequestContext, conversation_id: uuid.UUID, before: uuid.UUID | None, limit: int) -> dict[str, Any]:
    account = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        me = await _participant(conn, conversation_id, account)
        rows = await db.fetch_all(
            conn,
            "SELECT m.*, t.text AS translation FROM messaging.messages m "
            "LEFT JOIN messaging.message_translations t ON t.message_id = m.id AND t.locale = :loc "
            "WHERE m.conversation_id = :c AND (CAST(:before AS uuid) IS NULL OR m.id < :before) "
            "ORDER BY m.id DESC LIMIT :lim",
            {"c": conversation_id, "before": before, "lim": limit + 1,
             "loc": me["preferred_locale"] or ctx.actor.locale})
        if rows and before is None and await mark_delivered(conn, conversation_id, account, rows[0]["id"]):
            await emit(conn, ctx, event_type="conversation.delivered", aggregate_type="conversation",
                       aggregate_id=conversation_id, payload={"message_id": str(rows[0]["id"]), "account_id": str(account)})
        peers = await db.fetch_all(
            conn, "SELECT p.account_id, p.last_read_message_id, p.last_delivered_message_id, p.role, a.display_name, "
                  "a.handle, a.kind, coalesce((SELECT o.logo_media_id FROM identity.organizations o WHERE o.id = a.organization_id), a.avatar_media_id) AS picture, "
                  "coalesce(ra.enabled, false) AS agent_enabled, ra.name AS agent_name "
                  "FROM messaging.participants p JOIN identity.accounts a ON a.id = p.account_id "
                  "LEFT JOIN messaging.reply_agents ra ON ra.account_id = p.account_id "
                  "WHERE p.conversation_id = :c AND p.account_id <> :a AND p.left_at IS NULL", {"c": conversation_id, "a": account})
        receipts = await _receipts_on(conn, [account, *[p["account_id"] for p in peers]])
        mine_agent = await db.fetch_one(conn, "SELECT enabled, name, mode FROM messaging.reply_agents WHERE account_id = :a",
                                        {"a": account})
        from vendii.modules.profiles.service import picture_urls

        pics = await picture_urls(conn, [p["picture"] for p in peers])
        files = await _attachments(conn, get_settings(),
                                   [r["id"] for r in rows[:limit]
                                    if r["kind"] in {"image", "voice", "document"} and not r["deleted_at"]])
        listing = await db.fetch_one(
            conn,
            "SELECT l.id, l.public_code, l.title, l.status, l.price_amount, l.price_currency, l.price_period, "
            "d.card->'cover' AS cover FROM messaging.conversations c JOIN listing.listings l ON l.id = c.listing_id "
            "LEFT JOIN search.listing_documents d ON d.listing_id = l.id WHERE c.id = :c", {"c": conversation_id})
        closed = await closed_reason(conn, conversation_id)
    share = receipts.get(str(account), True) and all(receipts.get(str(p["account_id"]), True) for p in peers)
    read_ids = [str(p["last_read_message_id"]) for p in peers if p["last_read_message_id"]]
    delivered_ids = [str(p["last_delivered_message_id"]) for p in peers if p["last_delivered_message_id"]]
    items = [{**_msg_out(r), "translation": r["translation"] if me["auto_translate"] and not r["deleted_at"] else None,
              "attachments": files.get(str(r["id"]), [])} for r in rows[:limit]]
    return {"items": items, "next_before": str(rows[limit - 1]["id"]) if len(rows) > limit else None,
            # Ticks: a message of yours is "seen" if its id <= peer_read_id, "delivered" if <= peer_delivered_id.
            "peer_read_id": (min(read_ids) if read_ids else None) if share else None,
            "peer_delivered_id": min(delivered_ids) if delivered_ids else None,
            "participants": [{**{k: p[k] for k in ("account_id", "role", "display_name", "handle", "kind",
                                                     "agent_enabled", "agent_name")},
                              "picture": pics.get(str(p["picture"])) if p["picture"] else None} for p in peers],
            "listing": dict(listing) if listing else None,
            "closed": closed,
            "my_agent": mine_agent, "pinned": me["pinned"], "archived": me.get("archived", False),
            "muted_until": me["muted_until"], "agent_paused": me.get("agent_paused", False)}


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
