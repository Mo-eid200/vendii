"""Payments for merchants: every booking's money, fees and payout date; staff record payouts."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query

from vendii.core.deps import UserCtx, require_staff
from vendii.modules.payouts import service

router = APIRouter(tags=["payouts"])


@router.get("/v1/me/payments")
async def mine(ctx: UserCtx,
               status: Annotated[str | None, Query(pattern=r"^(pending|held|due|paid|owed|settled|cancelled)$")] = None,
               source: Annotated[str | None, Query(pattern=r"^(car_rental|stay)$")] = None,
               limit_: Annotated[int, Query(alias="limit", ge=1, le=100)] = 50,
               offset: Annotated[int, Query(ge=0, le=10_000)] = 0) -> dict[str, Any]:
    """The bookings ledger of the account you act as: what each booking brought in, the fees, what you receive
    (card) or owe (cash), and when."""
    return await service.mine(ctx, status=status, source=source, limit=limit_, offset=offset)


@router.get("/v1/me/payments/{payout_id}")
async def one(payout_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.get(ctx, payout_id)


@router.post("/v1/admin/payouts/{payout_id}/record", dependencies=[require_staff("finance.write")])
async def record(payout_id: uuid.UUID, body: service.RecordIn, ctx: UserCtx) -> dict[str, Any]:
    """Staff: a payout went to the merchant, or the fee a merchant owed came in, with its bank or cash reference."""
    return await service.record(ctx, payout_id, body)
