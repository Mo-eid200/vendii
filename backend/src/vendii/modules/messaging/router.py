from __future__ import annotations

import asyncio
import contextlib
import uuid
from datetime import datetime
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from vendii.config import get_settings
from vendii.core.deps import UserCtx, limit
from vendii.core.redis import REALTIME_CHANNEL, redis
from vendii.core.security import decode_access_token
from vendii.modules.messaging import service
from vendii.modules.messaging.service import SendIn, StartIn

router = APIRouter(tags=["messaging"])


@router.post("/v1/conversations", status_code=201,
             dependencies=[limit("conv_start", per_ip=60, window_s=3600, per_user=40)])
async def start(body: StartIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.start_listing_conversation(ctx, body)


@router.get("/v1/conversations")
async def inbox(ctx: UserCtx, before: datetime | None = None,
                limit_: Annotated[int, Query(alias="limit", ge=1, le=100)] = 30) -> list[dict[str, Any]]:
    return await service.inbox(ctx, before, limit_)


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
    """Push channel. The client sends {"token": "<access token>"} as the first frame (tokens never go
    in URLs, which end up in logs). Server pushes events for the authenticated account."""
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
    pubsub = redis().pubsub()
    await pubsub.subscribe(REALTIME_CHANNEL.format(account_id=claims.account_id))
    await ws.send_json({"type": "ready", "account_id": str(claims.account_id)})

    async def pump() -> None:
        async for msg in pubsub.listen():
            if msg.get("type") == "message":
                await ws.send_text(msg["data"])

    async def expire() -> None:
        import time

        await asyncio.sleep(max(claims.expires_at - time.time(), 0))
        await ws.close(code=4401, reason="token expired")

    async def heartbeat() -> None:
        while True:
            data = await ws.receive_text()      # client pings; also detects disconnects
            if data == "ping":
                await ws.send_text("pong")

    tasks = [asyncio.create_task(t()) for t in (pump, expire, heartbeat)]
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
