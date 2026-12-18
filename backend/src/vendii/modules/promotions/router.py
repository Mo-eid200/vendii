"""Promote a listing: options and prices, live quote, checkout, test payment, card-payment webhook."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Header, Request, Response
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


class PromoPick(BaseModel):
    """What the seller picked on the posting page, kept while the listing waits for review."""
    tier: str | None = Field(default=None, max_length=40)
    tierDur: str = Field(default="7d", max_length=6)
    ribbons: dict[str, str] = Field(default_factory=dict, max_length=12)
    flashOn: bool = False
    flashDur: str = Field(default="3d", max_length=6)
    flashPrice: str = Field(default="", max_length=20)
    social: str | None = Field(default=None, max_length=40)
    socialDur: str = Field(default="7d", max_length=6)


class PickIn(BaseModel):
    pick: PromoPick | None = None   # None clears it


@router.put("/v1/listings/{listing_id}/promote/pick")
async def save_pick(listing_id: uuid.UUID, body: PickIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.save_pick(ctx, listing_id, body.pick.model_dump() if body.pick else None)


class SectorQuoteIn(OrderIn):
    sector: str = Field(max_length=40)
    price_amount: int | None = Field(default=None, ge=0)
    price_currency: str | None = Field(default=None, min_length=3, max_length=3)


@router.get("/v1/promotions/offer")
async def offer(sector: str, ctx: UserCtx) -> dict[str, Any]:
    """Promotion options for a listing still being written (picked before publishing)."""
    return await service.offer_for_sector(ctx, sector[:40])


@router.post("/v1/promotions/quote")
async def sector_quote(body: SectorQuoteIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.quote_for_sector(ctx, body.sector, body.price_amount, body.price_currency,
                                          [i.model_dump() for i in body.items])


@router.post("/v1/promotions/orders/{order_id}/pay-test")
async def pay_test(order_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Development only: completes a test-mode order without moving money."""
    return await service.pay_test(settings, ctx, order_id)


@router.get("/v1/me/promotions/orders")
async def my_orders(ctx: UserCtx) -> list[dict[str, Any]]:
    return await service.my_orders(ctx)


@router.post("/v1/payments/2checkout/ipn", include_in_schema=False)
async def twocheckout_ipn(request: Request, settings: SettingsDep) -> Response:
    """2Checkout's Instant Payment Notification (set this URL in 2Checkout → Integrations → Webhooks & API → IPN)."""
    receipt = await service.handle_2checkout_ipn(settings, await request.body())
    return Response(content=receipt, media_type="text/plain")


@router.post("/v1/payments/stripe/webhook", include_in_schema=False)
async def stripe_webhook(request: Request, settings: SettingsDep,
                         stripe_signature: str = Header(default="", alias="Stripe-Signature")) -> dict[str, str]:
    return await service.handle_stripe_webhook(settings, await request.body(), stripe_signature)
