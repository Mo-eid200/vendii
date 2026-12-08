"""Advertise on VENDII: catalogue, orders, payment, the conversation with the marketing desk, and the desk itself."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from vendii.core.context import RequestContext
from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.core.errors import Forbidden
from vendii.modules.admin.router import Staff
from vendii.modules.marketing import service

router = APIRouter(tags=["marketing"])

Link = Field(default=None, max_length=500, pattern=r"^(https://|/)")


class OrderIn(BaseModel):
    kind: Literal["banner", "service", "inquiry"]
    plan_key: str | None = Field(default=None, max_length=60)
    service_key: str | None = Field(default=None, max_length=40)
    service_days: int | None = Field(default=None, ge=1, le=365)
    with_design: bool = False
    starts_at: datetime | None = None
    link_url: str | None = Link
    headline: str | None = Field(default=None, max_length=120)
    brief: str | None = Field(default=None, max_length=4000)
    desktop_asset_id: uuid.UUID | None = None
    mobile_asset_id: uuid.UUID | None = None
    listing_id: uuid.UUID | None = None


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)
    asset_id: uuid.UUID | None = None


class DeliverIn(BaseModel):
    desktop_asset_id: uuid.UUID | None = None
    mobile_asset_id: uuid.UUID | None = None
    link_url: str | None = Link
    headline: str | None = Field(default=None, max_length=120)
    deliverable_url: str | None = Field(default=None, max_length=500, pattern=r"^https://")
    note: str | None = Field(default=None, max_length=4000)


@router.get("/v1/marketing/catalog")
async def catalog(ctx: Ctx) -> dict[str, Any]:
    """Slots with their sizes and prices, design and social media packages; anyone can read it."""
    return await service.catalog(ctx)


@router.post("/v1/marketing/orders", dependencies=[limit("mk_order", per_ip=20, window_s=3600, per_user=20)])
async def create(body: OrderIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.create_order(settings, ctx, body.model_dump(), ctx.actor.locale)


@router.post("/v1/marketing/orders/{order_id}/pay-test")
async def pay_test(order_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.pay_test(settings, ctx, order_id)


@router.get("/v1/marketing/orders")
async def mine(ctx: UserCtx) -> list[dict[str, Any]]:
    return await service.my_orders(ctx)


@router.get("/v1/marketing/orders/{order_id}")
async def one(order_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.get_order(ctx, order_id)


@router.post("/v1/marketing/orders/{order_id}/messages", dependencies=[limit("mk_msg", per_ip=60, window_s=600, per_user=60)])
async def message(order_id: uuid.UUID, body: MessageIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.customer_message(settings, ctx, order_id, body.body, body.asset_id)


# --- the marketing desk (dashboard staff: same sign-in rules as the rest of the dashboard) ----------------------

def _need(ctx: RequestContext, permission: str) -> None:
    if not ctx.actor.has_staff(permission):
        raise Forbidden("the marketing desk needs the ads permission", code="staff_permission")

@router.get("/v1/admin/marketing/orders")
async def desk(ctx: Staff, status: str | None = Query(default=None, max_length=20)) -> list[dict[str, Any]]:
    _need(ctx, "ads.read")
    return await service.desk_orders(status)


@router.get("/v1/admin/marketing/orders/{order_id}")
async def desk_one(order_id: uuid.UUID, ctx: Staff) -> dict[str, Any]:
    _need(ctx, "ads.read")
    return await service.desk_order(ctx, order_id)


@router.post("/v1/admin/marketing/orders/{order_id}/messages")
async def desk_message(order_id: uuid.UUID, body: MessageIn, ctx: Staff) -> dict[str, Any]:
    _need(ctx, "ads.write")
    return await service.staff_message(ctx, order_id, body.body, body.asset_id)


@router.post("/v1/admin/marketing/orders/{order_id}/deliver")
async def desk_deliver(order_id: uuid.UUID, body: DeliverIn, ctx: Staff, settings: SettingsDep) -> dict[str, Any]:
    _need(ctx, "ads.write")
    return await service.deliver(settings, ctx, order_id, body.model_dump())
