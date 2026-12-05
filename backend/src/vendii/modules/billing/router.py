"""Plans: public price list, the account's plan and meters, checkout, cancel/resume."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.modules.billing import service

router = APIRouter(tags=["billing"])


class CheckoutIn(BaseModel):
    plan_key: str = Field(min_length=1, max_length=40)


@router.get("/v1/plans")
async def plans(ctx: Ctx, audience: Literal["individual", "organization"] | None = None) -> list[dict[str, Any]]:
    return await service.plans(ctx.actor.locale, audience)


@router.get("/v1/me/plan")
async def my_plan(ctx: UserCtx) -> dict[str, Any]:
    """For the account in X-Acting-Account (a business) or the person's own account."""
    return await service.mine(ctx)


@router.post("/v1/me/plan/checkout", dependencies=[limit("plan_checkout", per_ip=30, window_s=600)])
async def checkout(body: CheckoutIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.subscribe(settings, ctx, body.plan_key, ctx.actor.locale)


@router.post("/v1/subscriptions/{subscription_id}/pay-test")
async def pay_test(subscription_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Development only: completes a test-mode checkout without moving money."""
    return await service.pay_test(settings, ctx, subscription_id)


@router.post("/v1/me/plan/cancel")
async def cancel(ctx: UserCtx) -> dict[str, Any]:
    return await service.cancel(ctx)


@router.post("/v1/me/plan/resume")
async def resume(ctx: UserCtx) -> dict[str, Any]:
    return await service.resume(ctx)
