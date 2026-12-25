"""Stays: the search by dates and guests, a property's page and booking, reservations, and the owner's setup."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.core.errors import ValidationFailed
from vendii.modules.stays import service

router = APIRouter(tags=["stays"])


class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


_KEYS = r"^[a-z0-9_]+(,[a-z0-9_]+){0,19}$"


def _csv(v: str | None) -> list[str]:
    return [x for x in (v or "").split(",") if x]


@router.get("/v1/stays/search")
async def search(ctx: Ctx, settings: SettingsDep, check_in: date, check_out: date,
                 adults: Annotated[int, Query(ge=1, le=300)] = 2, children: Annotated[int, Query(ge=0, le=200)] = 0,
                 rooms: Annotated[int, Query(ge=1, le=50)] = 1,
                 location: Annotated[str | None, Query(max_length=200, pattern=r"^[a-z0-9_.]+$")] = None,
                 type_: Annotated[str | None, Query(alias="type", max_length=300, pattern=_KEYS)] = None,
                 stars: Annotated[str | None, Query(max_length=20, pattern=r"^[1-5](,[1-5]){0,4}$")] = None,
                 amenities: Annotated[str | None, Query(max_length=600, pattern=_KEYS)] = None,
                 price_max: Annotated[str | None, Query(max_length=20, pattern=r"^\d+(\.\d{1,3})?$")] = None,
                 currency: Annotated[str | None, Query(pattern=r"^[A-Z]{3}$")] = None,
                 free_cancellation: bool = False, breakfast: bool = False, pay_at_property: bool = False,
                 instant: bool = False, score_min: Annotated[float | None, Query(ge=0, le=10)] = None,
                 bbox: Annotated[str | None, Query(max_length=100,
                                                   pattern=r"^-?\d+(\.\d+)?(,-?\d+(\.\d+)?){3}$")] = None,
                 sort: Annotated[str, Query(pattern=r"^(recommended|price_asc|price_desc|score|stars)$")] = "recommended",
                 limit_: Annotated[int, Query(alias="limit", ge=1, le=60)] = 24,
                 offset: Annotated[int, Query(ge=0, le=2000)] = 0) -> dict[str, Any]:
    """Places with rooms free for every night asked, each priced for the whole stay: the Stays search, apart from
    the general one, with the filters guests look for (type of place, stars, price, free cancellation, breakfast,
    pay at the property, guest score, facilities) and a map area."""
    from vendii.core.money import MINOR_UNITS

    box: tuple[float, float, float, float] | None = None
    if bbox:
        w, s, e, n = (float(x) for x in bbox.split(","))
        if not (-180 <= w <= 180 and -180 <= e <= 180 and -90 <= s <= n <= 90):
            raise ValidationFailed("bad map area", code="bad_filter")
        box = (w, s, e, n)
    pmax = None
    if price_max is not None:
        pmax = round(float(price_max) * 10 ** MINOR_UNITS.get(currency or "EUR", 2))
    types = [t for t in _csv(type_) if t in service.PROPERTY_TYPES]
    amen = [a for a in _csv(amenities) if a in service.AMENITIES]
    filters = service.SearchFilters(
        types=types, stars=[int(x) for x in _csv(stars)], amenities=amen, price_max=pmax,
        free_cancellation=free_cancellation, breakfast=breakfast, pay_at_property=pay_at_property, instant=instant,
        score_min=score_min, bbox=box, sort=sort)
    return await service.search(settings, ctx, check_in=check_in, check_out=check_out, adults=adults,
                                children=children, rooms=rooms, location=location, filters=filters, limit=limit_,
                                offset=offset)


@router.get("/v1/stays/{listing_id}")
async def page(listing_id: uuid.UUID, ctx: Ctx, settings: SettingsDep, check_in: date | None = None,
               check_out: date | None = None, adults: Annotated[int, Query(ge=1, le=300)] = 2,
               children: Annotated[int, Query(ge=0, le=200)] = 0,
               rooms: Annotated[int, Query(ge=1, le=50)] = 1) -> dict[str, Any]:
    if (check_in is None) != (check_out is None):
        raise ValidationFailed("give both dates, or neither", code="bad_dates")
    return await service.property_page(settings, ctx, listing_id, check_in=check_in, check_out=check_out,
                                       adults=adults, children=children, rooms=rooms)


@router.post("/v1/stays/{listing_id}/quote", dependencies=[limit("stay_quote", per_ip=300, per_user=200, window_s=3600)])
async def quote(listing_id: uuid.UUID, body: service.StayIn, ctx: Ctx) -> dict[str, Any]:
    return await service.make_quote(ctx, listing_id, body)


@router.post("/v1/stays/{listing_id}/reservations", status_code=201,
             dependencies=[limit("stay_book", per_ip=60, per_user=20, window_s=3600)])
async def book(listing_id: uuid.UUID, body: service.BookIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.book(settings, ctx, listing_id, body)


# --- the owner's setup ------------------------------------------------------------------------------------------

@router.get("/v1/listings/{listing_id}/stay")
async def get_setup(listing_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.get_setup(ctx, listing_id)


@router.put("/v1/listings/{listing_id}/stay")
async def put_property(listing_id: uuid.UUID, body: service.PropertyIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.put_property(ctx, listing_id, body)


@router.post("/v1/listings/{listing_id}/stay/rooms", status_code=201)
async def add_room(listing_id: uuid.UUID, body: service.RoomIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.add_room(ctx, listing_id, body)


@router.put("/v1/listings/{listing_id}/stay/rooms/{room_id}")
async def update_room(listing_id: uuid.UUID, room_id: uuid.UUID, body: service.RoomIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.update_room(ctx, listing_id, room_id, body)


@router.post("/v1/listings/{listing_id}/stay/rooms/{room_id}/calendar",
             dependencies=[limit("stay_ical", per_ip=30, per_user=20, window_s=3600)])
async def rotate_room_calendar(listing_id: uuid.UUID, room_id: uuid.UUID, ctx: UserCtx,
                               off: Annotated[bool, Query()] = False) -> dict[str, Any]:
    return await service.rotate_room_ical(ctx, listing_id, room_id, off=off)


@router.get("/v1/stays/calendar/{token}.ics", include_in_schema=False,
            dependencies=[limit("stay_ical_feed", per_ip=120, window_s=3600)])
async def room_calendar(token: str) -> Response:
    body = await service.room_ical(token)
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Cache-Control": "private, max-age=300", "X-Robots-Tag": "noindex"})


@router.delete("/v1/listings/{listing_id}/stay/rooms/{room_id}")
async def delete_room(listing_id: uuid.UUID, room_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.delete_room(ctx, listing_id, room_id)


@router.put("/v1/listings/{listing_id}/stay/rates")
async def set_rates(listing_id: uuid.UUID, body: service.RateIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.set_rates(ctx, listing_id, body)


@router.post("/v1/listings/{listing_id}/stay/blocks")
async def add_block(listing_id: uuid.UUID, body: service.BlockIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.add_block(ctx, listing_id, body)


@router.delete("/v1/listings/{listing_id}/stay/blocks/{block_id}")
async def remove_block(listing_id: uuid.UUID, block_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.remove_block(ctx, listing_id, block_id)


@router.get("/v1/listings/{listing_id}/stay/calendar")
async def calendar(listing_id: uuid.UUID, ctx: UserCtx, start: date, end: date) -> dict[str, Any]:
    return await service.calendar(ctx, listing_id, start, end)


# --- reservations -------------------------------------------------------------------------------------------------

@router.get("/v1/me/stays")
async def mine(ctx: UserCtx, role: Literal["guest", "host"] = "guest",
               scope: Literal["upcoming", "past"] = "upcoming") -> dict[str, Any]:
    return await service.mine(ctx, role=role, scope=scope)


@router.get("/v1/stays/reservations/{res_id}")
async def get(res_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.get(ctx, res_id)


@router.post("/v1/stays/reservations/{res_id}/accept")
async def accept(res_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.accept(settings, ctx, res_id)


@router.post("/v1/stays/reservations/{res_id}/decline")
async def decline(res_id: uuid.UUID, body: ReasonIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.decline(ctx, res_id, body.reason)


@router.post("/v1/stays/reservations/{res_id}/cancel")
async def cancel(res_id: uuid.UUID, body: ReasonIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.cancel(ctx, res_id, body.reason)


@router.post("/v1/stays/reservations/{res_id}/pay-test")
async def pay_test(res_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Card payment in test mode (no money moves) until a payment provider is set up."""
    return await service.pay_test(settings, ctx, res_id)


@router.post("/v1/stays/reservations/{res_id}/check-in")
async def check_in(res_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.check_in(ctx, res_id)


@router.post("/v1/stays/reservations/{res_id}/check-out")
async def check_out(res_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.check_out(ctx, res_id)


@router.post("/v1/stays/reservations/{res_id}/no-show")
async def no_show(res_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.no_show(ctx, res_id)


@router.post("/v1/stays/reservations/{res_id}/review")
async def review(res_id: uuid.UUID, body: service.ReviewIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.review(ctx, res_id, body)
