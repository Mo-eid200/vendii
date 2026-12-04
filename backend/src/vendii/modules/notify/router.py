from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query

from vendii.core import db
from vendii.core.deps import UserCtx

router = APIRouter(tags=["notifications"])


@router.get("/v1/notifications")
async def list_(ctx: UserCtx, before: datetime | None = None,
                limit_: Annotated[int, Query(alias="limit", ge=1, le=100)] = 30) -> dict[str, Any]:
    acc = ctx.actor.require_account()
    async with db.read_only() as conn:
        items = await db.fetch_all(
            conn, "SELECT id, kind, title_key, params, link, read_at, created_at FROM notify.notifications "
                  "WHERE account_id = :a AND (CAST(:b AS timestamptz) IS NULL OR created_at < :b) "
                  "ORDER BY created_at DESC LIMIT :l", {"a": acc, "b": before, "l": limit_})
        unread = await db.fetch_val(conn, "SELECT count(*) FROM notify.notifications WHERE account_id = :a "
                                          "AND read_at IS NULL", {"a": acc})
    return {"items": items, "unread": unread}


@router.post("/v1/notifications/read", status_code=204)
async def mark_read(ctx: UserCtx, ids: list[uuid.UUID] | None = None) -> None:
    async with db.transaction(ctx) as conn:
        await db.execute(conn, "UPDATE notify.notifications SET read_at = now() WHERE account_id = :a AND read_at IS NULL "
                               "AND (CAST(:ids AS uuid[]) IS NULL OR id = ANY(:ids))",
                         {"a": ctx.actor.require_account(), "ids": ids})
