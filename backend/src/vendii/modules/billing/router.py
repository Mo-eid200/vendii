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


# --- invoices -------------------------------------------------------------------------------------------------

class BillingProfileIn(BaseModel):
    legal_name: str | None = Field(default=None, max_length=200)
    vat_number: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=100)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    email: str | None = Field(default=None, max_length=254)


@router.get("/v1/me/invoices")
async def my_invoices(ctx: UserCtx) -> dict[str, Any]:
    from vendii.modules.billing import invoices

    return {"items": await invoices.mine(ctx)}


@router.get("/v1/me/invoices/{invoice_id}")
async def my_invoice(invoice_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    from vendii.modules.billing import invoices

    return await invoices.one(ctx, invoice_id)


@router.get("/v1/me/billing-profile")
async def billing_profile(ctx: UserCtx) -> dict[str, Any]:
    from vendii.modules.billing import invoices

    return await invoices.get_profile(ctx)


@router.put("/v1/me/billing-profile")
async def save_billing_profile(body: BillingProfileIn, ctx: UserCtx) -> dict[str, Any]:
    from vendii.modules.billing import invoices

    data = body.model_dump()
    if data.get("country_code"):
        data["country_code"] = data["country_code"].upper()
    return await invoices.save_profile(ctx, data)
