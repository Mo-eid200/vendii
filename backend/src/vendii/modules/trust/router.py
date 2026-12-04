from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from vendii.core import db
from vendii.core.deps import Ctx, UserCtx, limit
from vendii.modules.trust import service

router = APIRouter(tags=["trust"])


class ReportIn(BaseModel):
    subject_type: Literal["listing", "account", "message", "review"]
    subject_id: uuid.UUID
    reason: Literal["scam", "duplicate", "wrong_info", "already_sold", "offensive", "fake_photos", "wrong_price", "other"]
    details: str | None = Field(default=None, max_length=2000)


@router.post("/v1/reports", status_code=201, dependencies=[limit("report", per_ip=30, window_s=3600, per_user=20)])
async def report(body: ReportIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.report(ctx, body.subject_type, body.subject_id, body.reason, body.details)


@router.get("/v1/accounts/{account_id}/trust")
async def trust(account_id: uuid.UUID, ctx: Ctx) -> dict[str, Any]:
    async with db.read_only() as conn:
        return await service.badges_for(conn, account_id)
