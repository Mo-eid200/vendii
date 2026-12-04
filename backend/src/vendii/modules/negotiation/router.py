from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from vendii.core.deps import SettingsDep, UserCtx, limit
from vendii.modules.deal import service as deals
from vendii.modules.negotiation import service
from vendii.modules.negotiation.service import MandateIn, OfferIn, OpenIn

router = APIRouter(tags=["negotiation & deals"])


@router.post("/v1/negotiations", status_code=201, dependencies=[limit("neg_open", per_ip=60, window_s=3600, per_user=30)])
async def open_(body: OpenIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.open_negotiation(ctx, body)


@router.get("/v1/negotiations/{negotiation_id}")
async def view(negotiation_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.view(ctx, negotiation_id)


@router.post("/v1/negotiations/{negotiation_id}/offers", status_code=201)
async def counter(negotiation_id: uuid.UUID, body: OfferIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.counter(ctx, negotiation_id, body)


@router.post("/v1/offers/{offer_id}/accept")
async def accept(offer_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.respond(settings, ctx, offer_id, "accept")


@router.post("/v1/offers/{offer_id}/reject")
async def reject(offer_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.respond(settings, ctx, offer_id, "reject")


@router.put("/v1/negotiations/{negotiation_id}/mandate")
async def mandate(negotiation_id: uuid.UUID, body: MandateIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Let the VENDII agent negotiate within private limits. The limit is sealed and never returned."""
    return await service.set_mandate(settings, ctx, negotiation_id, body)


class DealEvent(BaseModel):
    event: str


@router.get("/v1/deals/{deal_id}")
async def deal(deal_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await deals.view(ctx, deal_id)


@router.post("/v1/deals/{deal_id}/events")
async def deal_event(deal_id: uuid.UUID, body: DealEvent, ctx: UserCtx) -> dict[str, Any]:
    return await deals.fire(ctx, deal_id, body.event)
