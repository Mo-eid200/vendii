from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel

from vendii.core.deps import SettingsDep, UserCtx, limit
from vendii.modules.deal import service as deals
from vendii.modules.negotiation import agents, service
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


@router.delete("/v1/negotiations/{negotiation_id}/mandate")
async def revoke_mandate(negotiation_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.revoke_mandate(ctx, negotiation_id)


class ConfirmIn(BaseModel):
    decision: Literal["confirm", "decline"]


@router.get("/v1/me/negotiations")
async def mine(ctx: UserCtx, role: Literal["buying", "selling", "all"] = "all",
               status: Literal["open", "closed", "all"] = "all") -> list[dict[str, Any]]:
    return await service.my_negotiations(ctx, role, status)


@router.post("/v1/negotiations/{negotiation_id}/confirm")
async def confirm(negotiation_id: uuid.UUID, body: ConfirmIn, ctx: UserCtx) -> dict[str, Any]:
    """Say yes (or no) to the price both agents reached. The deal opens when both people confirm."""
    return await service.confirm(ctx, negotiation_id, body.decision)


@router.get("/v1/me/listing-agents")
async def my_listing_agents(ctx: UserCtx) -> list[dict[str, Any]]:
    """The listings of the account you act as, with each one's agent settings (the lowest price stays sealed)."""
    return await agents.my_listing_agents(ctx)


@router.get("/v1/listings/{listing_id}/agent")
async def get_listing_agent(listing_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await agents.listing_agent(ctx, listing_id)


@router.put("/v1/listings/{listing_id}/agent")
async def put_listing_agent(listing_id: uuid.UUID, body: agents.ListingAgentIn, ctx: UserCtx,
                            settings: SettingsDep) -> dict[str, Any]:
    """Let an agent answer every offer on this listing, never below your sealed lowest price."""
    return await agents.set_listing_agent(settings, ctx, listing_id, body)


@router.post("/v1/negotiations/{negotiation_id}/continue-in-chat")
async def continue_in_chat(negotiation_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """From the best-offers report: the seller continues with this buyer personally, in their listing chat."""
    from vendii.modules.integrations import deal_agent

    return await deal_agent.continue_with(settings, ctx, negotiation_id)


@router.delete("/v1/listings/{listing_id}/agent", status_code=204)
async def delete_listing_agent(listing_id: uuid.UUID, ctx: UserCtx) -> None:
    await agents.stop_listing_agent(ctx, listing_id)


@router.get("/v1/me/hunts")
async def my_hunts(ctx: UserCtx) -> list[dict[str, Any]]:
    return await agents.my_hunts(ctx)


@router.post("/v1/hunts", status_code=201, dependencies=[limit("hunt_create", per_ip=30, window_s=3600, per_user=10)])
async def create_hunt(body: agents.HuntIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """An agent watches a saved search and negotiates on new matches, up to your sealed budget."""
    return await agents.create_hunt(settings, ctx, body)


@router.patch("/v1/hunts/{hunt_id}")
async def patch_hunt(hunt_id: uuid.UUID, body: agents.HuntPatch, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await agents.update_hunt(settings, ctx, hunt_id, body)


class DealEvent(BaseModel):
    event: str


@router.get("/v1/deals/{deal_id}")
async def deal(deal_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await deals.view(ctx, deal_id)


class DealOutcome(BaseModel):
    done: bool


@router.post("/v1/deals/{deal_id}/outcome")
async def deal_outcome(deal_id: uuid.UUID, body: DealOutcome, ctx: UserCtx) -> dict[str, Any]:
    """Each side says whether the deal happened; both saying yes completes it and opens reviews."""
    return await deals.confirm_outcome(ctx, deal_id, done=body.done)


@router.post("/v1/deals/{deal_id}/events")
async def deal_event(deal_id: uuid.UUID, body: DealEvent, ctx: UserCtx) -> dict[str, Any]:
    return await deals.fire(ctx, deal_id, body.event)
