"""Viewings: a listing's open slots and hours, requests, answers, the buyer's and the seller's lists, calendar files."""

from __future__ import annotations

import uuid
from datetime import datetime, time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.modules.scheduling import service

router = APIRouter(tags=["viewings"])


class HoursRow(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start: time
    end: time


class HoursIn(BaseModel):
    hours: list[HoursRow] = Field(max_length=21)


class RequestIn(BaseModel):
    start: datetime
    kind: Literal["viewing", "virtual_viewing"] = "viewing"
    note: str | None = Field(default=None, max_length=1000)


class ProposeIn(BaseModel):
    start: datetime


class CancelIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class OutcomeIn(BaseModel):
    attended: bool


@router.get("/v1/listings/{listing_id}/viewings/slots")
async def slots(listing_id: uuid.UUID, ctx: Ctx) -> dict[str, Any]:
    return await service.slots(ctx, listing_id)


@router.post("/v1/listings/{listing_id}/viewings", status_code=201,
             dependencies=[limit("viewing_request", per_ip=60, per_user=20, window_s=3600)])
async def request(listing_id: uuid.UUID, body: RequestIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.request(ctx, listing_id, start=body.start, kind=body.kind, note=body.note)


@router.get("/v1/listings/{listing_id}/viewing-hours")
async def get_hours(listing_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.get_hours(ctx, listing_id)


@router.put("/v1/listings/{listing_id}/viewing-hours")
async def put_hours(listing_id: uuid.UUID, body: HoursIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.put_hours(ctx, listing_id, [(r.weekday, r.start, r.end) for r in body.hours])


@router.get("/v1/me/viewings")
async def mine(ctx: UserCtx, role: Annotated[Literal["guest", "host"], Query()] = "guest",
               scope: Annotated[Literal["upcoming", "past"], Query()] = "upcoming",
               limit_: Annotated[int, Query(alias="limit", ge=1, le=100)] = 50) -> dict[str, Any]:
    return {"items": await service.mine(ctx, role=role, scope=scope, limit=limit_)}


@router.get("/v1/viewings/{appointment_id}")
async def get(appointment_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.get(ctx, appointment_id)


@router.post("/v1/viewings/{appointment_id}/confirm")
async def confirm(appointment_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.confirm(ctx, appointment_id)


@router.post("/v1/viewings/{appointment_id}/propose",
             dependencies=[limit("viewing_propose", per_ip=120, per_user=60, window_s=3600)])
async def propose(appointment_id: uuid.UUID, body: ProposeIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.propose(ctx, appointment_id, body.start)


@router.post("/v1/viewings/{appointment_id}/cancel")
async def cancel(appointment_id: uuid.UUID, body: CancelIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.cancel(ctx, appointment_id, body.reason)


@router.post("/v1/viewings/{appointment_id}/outcome")
async def outcome(appointment_id: uuid.UUID, body: OutcomeIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.outcome(ctx, appointment_id, body.attended)


@router.get("/v1/viewings/{appointment_id}/calendar.ics")
async def calendar(appointment_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> Response:
    body = await service.calendar(ctx, settings, appointment_id)
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="vendii-viewing.ics"',
                             "Cache-Control": "private, no-store"})
