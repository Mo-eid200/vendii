"""Promote a listing: options and prices, live quote, checkout, test payment, card-payment webhook."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, Field

from vendii.core.deps import SettingsDep, UserCtx, limit
from vendii.modules.promotions import service

router = APIRouter(tags=["promotions"])


class Item(BaseModel):
    product_key: str = Field(max_length=40)
    duration_key: str = Field(max_length=6)
    flash_price: int | None = Field(default=None, gt=0)   # minor units


class OrderIn(BaseModel):
    items: list[Item] = Field(min_length=1, max_length=6)


@router.get("/v1/listings/{listing_id}/promote")
async def options(listing_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.catalog(ctx, listing_id)


@router.post("/v1/listings/{listing_id}/promote/quote")
async def quote(listing_id: uuid.UUID, body: OrderIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.quote(ctx, listing_id, [i.model_dump() for i in body.items])


@router.post("/v1/listings/{listing_id}/promote/checkout", dependencies=[limit("promote_checkout", per_ip=30, window_s=600)])
async def checkout(listing_id: uuid.UUID, body: OrderIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.checkout(settings, ctx, listing_id, [i.model_dump() for i in body.items], ctx.actor.locale)


@router.post("/v1/promotions/orders/{order_id}/pay-test")
async def pay_test(order_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Development only: completes a test-mode order without moving money."""
    return await service.pay_test(settings, ctx, order_id)


@router.get("/v1/me/promotions/orders")
async def my_orders(ctx: UserCtx) -> list[dict[str, Any]]:
    return await service.my_orders(ctx)


@router.post("/v1/payments/stripe/webhook", include_in_schema=False)
async def stripe_webhook(request: Request, settings: SettingsDep,
                         stripe_signature: str = Header(default="", alias="Stripe-Signature")) -> dict[str, str]:
    return await service.handle_stripe_webhook(settings, await request.body(), stripe_signature)
