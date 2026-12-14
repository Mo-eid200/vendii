from __future__ import annotations

import asyncio
import contextlib
import json
import time
import uuid
from datetime import datetime
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from vendii.config import get_settings
from vendii.core import db
from vendii.core.deps import SettingsDep, UserCtx, limit
from vendii.core.redis import REALTIME_CHANNEL, redis
from vendii.core.revocation import is_revoked
from vendii.core.security import decode_access_token
from vendii.modules.messaging import agent, presence, service
from vendii.modules.messaging.service import SendIn, StartIn

router = APIRouter(tags=["messaging"])


@router.post("/v1/conversations", status_code=201,
             dependencies=[limit("conv_start", per_ip=60, window_s=3600, per_user=40)])
async def start(body: StartIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.start_listing_conversation(ctx, body)


@router.get("/v1/conversations")
async def inbox(ctx: UserCtx, before: datetime | None = None,
                limit_: Annotated[int, Query(alias="limit", ge=1, le=100)] = 30,
                filter_: Annotated[service.InboxFilter, Query(alias="filter")] = "all",
                q: Annotated[str | None, Query(max_length=100)] = None) -> list[dict[str, Any]]:
    return await service.inbox(ctx, before, limit_, filter_, q)


@router.get("/v1/messages/search", dependencies=[limit("msg_search", per_ip=120, window_s=60)])
async def search_messages(ctx: UserCtx, q: Annotated[str, Query(min_length=2, max_length=100)]) -> list[dict[str, Any]]:
    return await service.search_messages(ctx, q)


@router.patch("/v1/conversations/{conversation_id}")
async def patch_conversation(conversation_id: uuid.UUID, body: service.ConversationPatch, ctx: UserCtx) -> dict[str, Any]:
    """Pin, archive or mute a conversation (only for you)."""
    return await service.update_conversation(ctx, conversation_id, body)


@router.get("/v1/me/assistant")
async def my_assistant(ctx: UserCtx) -> dict[str, Any]:
    return await agent.get_mine(ctx)


@router.put("/v1/me/assistant")
async def save_assistant(body: agent.AgentIn, ctx: UserCtx) -> dict[str, Any]:
    """Your reply agent: when it answers, how it sounds, and everything it may say on your behalf."""
    return await agent.save_mine(ctx, body)


class PreviewIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    listing_id: uuid.UUID | None = None


@router.post("/v1/me/assistant/preview", dependencies=[limit("assistant_preview", per_ip=60, window_s=600, per_user=40)])
async def preview_assistant(body: PreviewIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Try your assistant on a message. Nothing is sent."""
    return await agent.preview(settings, ctx, body.message, body.listing_id)


@router.post("/v1/conversations/{conversation_id}/agent-sessions", status_code=201,
             dependencies=[limit("agent_session", per_ip=30, window_s=3600, per_user=20)])
async def start_agent_session(conversation_id: uuid.UUID, body: agent.SessionIn, ctx: UserCtx) -> dict[str, Any]:
    """Your assistant asks the other side's assistant your questions; you get a summary."""
    return await agent.start_session(ctx, conversation_id, body)


@router.get("/v1/conversations/{conversation_id}/agent-sessions")
async def list_agent_sessions(conversation_id: uuid.UUID, ctx: UserCtx) -> list[dict[str, Any]]:
    return await agent.sessions(ctx, conversation_id)


class PauseIn(BaseModel):
    paused: bool


@router.put("/v1/conversations/{conversation_id}/assistant", status_code=204)
async def pause_assistant(conversation_id: uuid.UUID, body: PauseIn, ctx: UserCtx) -> None:
    """Pause or resume your assistant in this conversation only."""
    await agent.pause_here(ctx, conversation_id, body.paused)


@router.get("/v1/me/presence")
async def my_presence(ctx: UserCtx) -> dict[str, Any]:
    return await presence.mine(ctx)


@router.put("/v1/me/presence")
async def set_presence(body: presence.PresenceIn, ctx: UserCtx) -> dict[str, Any]:
    """Status (auto / away / busy / invisible), custom status, and privacy: last seen, read receipts, sounds."""
    return await presence.update_mine(ctx, body)


@router.get("/v1/presence")
async def get_presence(ctx: UserCtx, ids: Annotated[list[uuid.UUID], Query(max_length=200)]) -> dict[str, Any]:
    return await presence.statuses(ctx, ids)


@router.get("/v1/conversations/{conversation_id}/messages")
async def history(conversation_id: uuid.UUID, ctx: UserCtx, before: uuid.UUID | None = None,
                  limit_: Annotated[int, Query(alias="limit", ge=1, le=100)] = 50) -> dict[str, Any]:
    return await service.history(ctx, conversation_id, before, limit_)


@router.post("/v1/conversations/{conversation_id}/messages", status_code=201,
             dependencies=[limit("msg_send", per_ip=600, window_s=3600, per_user=300)])
async def send(conversation_id: uuid.UUID, body: SendIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.send(ctx, conversation_id, body)


@router.post("/v1/conversations/{conversation_id}/read", status_code=204)
async def read(conversation_id: uuid.UUID, message_id: uuid.UUID, ctx: UserCtx) -> None:
    await service.mark_read(ctx, conversation_id, message_id)


@router.websocket("/v1/realtime")
async def realtime(ws: WebSocket) -> None:
    """The one live channel per tab. Every update in the app (messages, receipts, typing, presence,
    notifications, offers, deals) arrives here.

    Client → server frames:  {"token"} (first, auth; tokens never go in URLs) · "ping" · {"type": "typing", "conversation_id"}
                             {"type": "delivered", "conversation_id", "message_id"} · {"type": "idle"} · {"type": "active"}
    Server → client frames:  {"type": "ready"} then events for this account; "pong".
    """
    settings = get_settings()
    origin = ws.headers.get("origin")
    if origin and origin not in settings.web_origins:
        await ws.close(code=4403)
        return
    await ws.accept()
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=10)
        claims = decode_access_token(str(first.get("token", "")), secret=settings.jwt_secret.get_secret_value(),
                                     issuer=settings.jwt_issuer)
    except (TimeoutError, jwt.InvalidTokenError, ValueError, KeyError):
        await ws.close(code=4401)
        return
    account = claims.account_id
    acting = first.get("acting") if isinstance(first, dict) else None
    if acting and str(acting) != str(account):
        try:
            account = uuid.UUID(str(acting))
        except ValueError:
            await ws.close(code=4403, reason="cannot act for that account")
            return
    if await is_revoked(claims.user_id, claims.expires_at, settings.access_token_ttl_s):
        await ws.close(code=4401, reason="signed out")
        return
    refusal = await _socket_refusal(claims.user_id, claims.account_id, account)
    if refusal:
        await ws.close(code=4403, reason=refusal)
        return
    conn_id = uuid.uuid4().hex
    pubsub = redis().pubsub()
    await pubsub.subscribe(REALTIME_CHANNEL.format(account_id=account))
    await presence.touch(account, conn_id, idle=False)
    await presence.broadcast(account)
    await ws.send_json({"type": "ready", "account_id": str(account)})
    member_of: set[str] = set()          # conversations already verified for this socket
    last_typing: dict[str, float] = {}

    async def is_member(cid: str) -> bool:
        if cid in member_of:
            return True
        async with db.engine().begin() as conn:
            ok = await db.fetch_val(conn, "SELECT 1 FROM messaging.participants WHERE conversation_id = CAST(:c AS uuid) "
                                          "AND account_id = :a AND left_at IS NULL", {"c": cid, "a": account})
        if ok:
            member_of.add(cid)
        return bool(ok)

    async def pump() -> None:
        async for msg in pubsub.listen():
            if msg.get("type") != "message":
                continue
            data = msg["data"]
            await ws.send_text(data if isinstance(data, str) else data.decode())
            if '"session.revoked"' in (data if isinstance(data, str) else data.decode()):
                await ws.close(code=4403, reason="signed out")
                return

    async def expire() -> None:
        # The token is checked once at connect; a long-lived socket re-checks it so a suspension, a password
        # reset or removal from a business team ends it within a minute, not when the token runs out.
        while (left := claims.expires_at - time.time()) > 0:
            await asyncio.sleep(min(left, RECHECK_S))
            if await is_revoked(claims.user_id, claims.expires_at, settings.access_token_ttl_s):
                await ws.close(code=4401, reason="signed out")
                return
            refusal = await _socket_refusal(claims.user_id, claims.account_id, account)
            if refusal:
                await ws.close(code=4403, reason=refusal)
                return
        await ws.close(code=4401, reason="token expired")

    async def inbound() -> None:
        while True:
            raw = await ws.receive_text()
            if raw == "ping":
                await presence.touch(account, conn_id)
                await ws.send_text("pong")
                continue
            try:
                frame = json.loads(raw)
            except ValueError:
                continue
            kind = frame.get("type") if isinstance(frame, dict) else None
            if kind in ("idle", "active"):
                await presence.touch(account, conn_id, idle=kind == "idle")
                await presence.broadcast(account)
            elif kind == "typing":
                cid = str(frame.get("conversation_id", ""))[:36]
                now = time.monotonic()
                if now - last_typing.get(cid, 0) < 2 or not await is_member(cid):
                    continue
                last_typing[cid] = now
                await _to_others(cid, account, {"type": "typing", "conversation_id": cid, "account_id": str(account)})
            elif kind == "delivered":
                cid, mid = str(frame.get("conversation_id", ""))[:36], str(frame.get("message_id", ""))[:36]
                if not await is_member(cid):
                    continue
                try:
                    c_uuid, m_uuid = uuid.UUID(cid), uuid.UUID(mid)
                except ValueError:
                    continue
                async with db.engine().begin() as conn:
                    moved = await service.mark_delivered(conn, c_uuid, account, m_uuid)
                if moved:
                    await _to_others(cid, account, {"type": "delivered", "conversation_id": cid, "message_id": mid,
                                                    "account_id": str(account)})

    tasks = [asyncio.create_task(t()) for t in (pump, expire, inbound)]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        for t in tasks:
            t.cancel()
        with contextlib.suppress(Exception):
            await pubsub.unsubscribe()
            await pubsub.aclose()
        with contextlib.suppress(Exception):
            await presence.drop(account, conn_id)
            live, _ = await presence.live_state(account)
            await presence.broadcast(account, went_offline=not live)


RECHECK_S = 60


async def _socket_refusal(user_id: uuid.UUID, own_account: uuid.UUID, account: uuid.UUID) -> str | None:
    """Why this user may not hold a live channel for `account` right now, or None. Acting for a business follows
    the same rule as the X-Acting-Account header: an active member with a working role."""
    async with db.engine().begin() as conn:
        if str(account) != str(own_account):
            ok = await db.fetch_val(
                conn,
                "SELECT 1 FROM identity.accounts a JOIN identity.organization_members m ON m.organization_id = a.organization_id "
                "WHERE a.id = :acc AND a.status = 'active' AND m.user_id = :uid AND m.removed_at IS NULL "
                "AND m.role IN ('owner','admin','manager','agent')",
                {"acc": account, "uid": user_id},
            )
            if not ok:
                return "cannot act for that account"
        active = await db.fetch_val(conn, "SELECT u.status = 'active' AND a.status = 'active' FROM identity.users u "
                                          "JOIN identity.accounts a ON a.id = :a WHERE u.id = :u",
                                    {"a": account, "u": user_id})
    return None if active else "account not active"


async def _to_others(conversation_id: str, account: uuid.UUID, event: dict[str, Any]) -> None:
    from vendii.modules.notify.service import push_realtime

    async with db.engine().begin() as conn:
        others = await db.fetch_all(conn, "SELECT account_id FROM messaging.participants WHERE conversation_id = CAST(:c AS uuid) "
                                          "AND account_id <> :a AND left_at IS NULL", {"c": conversation_id, "a": account})
    for o in others:
        await push_realtime(o["account_id"], event)
