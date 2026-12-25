"""Car rentals: the rental section (search by dates), a car's booking panel, bookings, the owner's fleet."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from vendii.core.deps import Ctx, SettingsDep, UserCtx, limit
from vendii.core.errors import ValidationFailed
from vendii.modules.carrental import service

router = APIRouter(tags=["car rentals"])


class ReasonIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class DriverIn(BaseModel):
    user_id: uuid.UUID | None = None


class DisputeIn(BaseModel):
    note: str = Field(min_length=10, max_length=2000)
    damage_amount: int | None = Field(default=None, ge=0, le=10_000_000_000)


class ReviewIn(BaseModel):
    overall: int = Field(ge=1, le=5)
    body: str | None = Field(default=None, max_length=2000)


class ConfirmIn(BaseModel):
    which: Literal["pickup", "return"]


_KEYS = r"^[a-z0-9_]+(,[a-z0-9_]+){0,9}$"


def _csv(v: str | None) -> list[str]:
    return [x for x in (v or "").split(",") if x]


@router.get("/v1/car-rentals/search")
async def search(ctx: Ctx, settings: SettingsDep, start: datetime, end: datetime,
                 location: Annotated[str | None, Query(max_length=200, pattern=r"^[a-z0-9_.]+$")] = None,
                 category: Annotated[str | None, Query(max_length=200, pattern=r"^vehicles(\.[a-z0-9_]+)*$")] = None,
                 driver: bool | None = None,
                 transmission: Annotated[str | None, Query(max_length=200, pattern=_KEYS)] = None,
                 fuel: Annotated[str | None, Query(max_length=200, pattern=_KEYS)] = None,
                 body: Annotated[str | None, Query(max_length=200, pattern=_KEYS)] = None,
                 make: Annotated[str | None, Query(max_length=60, pattern=r"^[a-z0-9_]+$")] = None,
                 seats: Annotated[int | None, Query(ge=1, le=60)] = None,
                 price_max: Annotated[str | None, Query(max_length=20, pattern=r"^\d+(\.\d{1,2})?$")] = None,
                 currency: Annotated[str, Query(pattern=r"^[A-Z]{3}$")] = "EUR",
                 instant: bool = False, free_cancellation: bool = False, unlimited_km: bool = False,
                 delivery: bool = False, one_way: bool = False, airport: bool = False,
                 pay: Annotated[str | None, Query(pattern=r"^(card|cash)$")] = None,
                 bbox: Annotated[str | None, Query(max_length=100,
                                                   pattern=r"^-?\d+(\.\d+)?(,-?\d+(\.\d+)?){3}$")] = None,
                 sort: Annotated[str, Query(pattern=r"^(recommended|price_asc|price_desc|rating|newest)$")] = "recommended",
                 limit_: Annotated[int, Query(alias="limit", ge=1, le=60)] = 24,
                 offset: Annotated[int, Query(ge=0, le=2000)] = 0) -> dict[str, Any]:
    """Cars for rent with a car free for the whole time asked, priced for those dates: the rental search, apart from
    the general one, with the filters renters look for (transmission, seats, fuel, price a day, free cancellation,
    unlimited km, delivery, one-way, how to pay) and a map area."""
    from vendii.core import db
    from vendii.modules.search.router import _to_eur_minor

    box: tuple[float, float, float, float] | None = None
    if bbox:
        w, s, e, n = (float(x) for x in bbox.split(","))
        if not (-180 <= w <= 180 and -180 <= e <= 180 and -90 <= s <= n <= 90):
            raise ValidationFailed("bad map area", code="bad_filter")
        box = (w, s, e, n)
    async with db.read_only() as conn:
        pmax = await _to_eur_minor(conn, price_max, currency)
    filters = service.SearchFilters(
        driver=driver, transmission=_csv(transmission), fuel=_csv(fuel), body=_csv(body), make=make, seats_min=seats,
        price_max_eur=pmax, instant=instant, free_cancellation=free_cancellation, unlimited_km=unlimited_km,
        delivery=delivery, one_way=one_way, airport=airport, pay=pay, bbox=box, sort=sort)
    return await service.search(settings, ctx, start=start, end=end, location=location, category=category,
                                filters=filters, limit=limit_, offset=offset)


@router.get("/v1/listings/{listing_id}/car-rental")
async def info(listing_id: uuid.UUID, ctx: Ctx, settings: SettingsDep) -> dict[str, Any]:
    return await service.public_info(settings, ctx, listing_id)


@router.post("/v1/listings/{listing_id}/car-rental/quote",
             dependencies=[limit("car_rental_quote", per_ip=300, per_user=200, window_s=3600)])
async def quote(listing_id: uuid.UUID, body: service.QuoteIn, ctx: Ctx, settings: SettingsDep) -> dict[str, Any]:
    return await service.make_quote(settings, ctx, listing_id, body)


@router.post("/v1/listings/{listing_id}/car-rentals", status_code=201,
             dependencies=[limit("car_rental_book", per_ip=60, per_user=20, window_s=3600)])
async def book(listing_id: uuid.UUID, body: service.BookIn, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.book(settings, ctx, listing_id, body)


@router.get("/v1/listings/{listing_id}/car-rental/terms")
async def get_terms(listing_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.get_terms(ctx, listing_id)


@router.put("/v1/listings/{listing_id}/car-rental/terms")
async def put_terms(listing_id: uuid.UUID, body: service.TermsIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.put_terms(ctx, listing_id, body)


@router.post("/v1/listings/{listing_id}/car-rental/blocks")
async def add_block(listing_id: uuid.UUID, body: service.BlockIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.add_block(ctx, listing_id, body)


@router.post("/v1/listings/{listing_id}/car-rental/calendar",
             dependencies=[limit("car_ical", per_ip=30, per_user=20, window_s=3600)])
async def rotate_calendar(listing_id: uuid.UUID, ctx: UserCtx, off: Annotated[bool, Query()] = False) -> dict[str, Any]:
    return await service.rotate_ical(ctx, listing_id, off=off)


@router.get("/v1/car-rentals/calendar/{token}.ics", include_in_schema=False,
            dependencies=[limit("car_ical_feed", per_ip=120, window_s=3600)])
async def car_calendar(token: str) -> Response:
    body = await service.ical(token)
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Cache-Control": "private, max-age=300", "X-Robots-Tag": "noindex"})


@router.delete("/v1/listings/{listing_id}/car-rental/blocks/{block_id}")
async def remove_block(listing_id: uuid.UUID, block_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.remove_block(ctx, listing_id, block_id)


@router.get("/v1/me/car-rentals")
async def mine(ctx: UserCtx, role: Literal["renter", "host"] = "renter",
               scope: Literal["upcoming", "past"] = "upcoming") -> dict[str, Any]:
    return await service.mine(ctx, role=role, scope=scope)


@router.get("/v1/me/car-rentals/fleet")
async def fleet(ctx: UserCtx, start: datetime, end: datetime) -> dict[str, Any]:
    return await service.fleet(ctx, start, end)


@router.get("/v1/car-rentals/{rental_id}")
async def get(rental_id: uuid.UUID, ctx: UserCtx) -> dict[str, Any]:
    return await service.get(ctx, rental_id)


@router.post("/v1/car-rentals/{rental_id}/accept")
async def accept(rental_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    return await service.accept(settings, ctx, rental_id)


@router.post("/v1/car-rentals/{rental_id}/decline")
async def decline(rental_id: uuid.UUID, body: ReasonIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.decline(ctx, rental_id, body.reason)


@router.post("/v1/car-rentals/{rental_id}/cancel")
async def cancel(rental_id: uuid.UUID, body: ReasonIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.cancel(ctx, rental_id, body.reason)


@router.post("/v1/car-rentals/{rental_id}/pay-test")
async def pay_test(rental_id: uuid.UUID, ctx: UserCtx, settings: SettingsDep) -> dict[str, Any]:
    """Card payment in test mode (no money moves) until a payment provider is set up."""
    return await service.pay_test(settings, ctx, rental_id)


@router.post("/v1/car-rentals/{rental_id}/pickup")
async def pickup(rental_id: uuid.UUID, body: service.CheckIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.pickup(ctx, rental_id, body)


@router.post("/v1/car-rentals/{rental_id}/return")
async def return_car(rental_id: uuid.UUID, body: service.CheckIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.return_car(ctx, rental_id, body)


@router.post("/v1/car-rentals/{rental_id}/confirm")
async def confirm(rental_id: uuid.UUID, body: ConfirmIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.confirm_check(ctx, rental_id, body.which)


@router.post("/v1/car-rentals/{rental_id}/driver")
async def driver(rental_id: uuid.UUID, body: DriverIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.assign_driver(ctx, rental_id, body.user_id)


@router.post("/v1/car-rentals/{rental_id}/dispute")
async def dispute(rental_id: uuid.UUID, body: DisputeIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.dispute(ctx, rental_id, body.note, body.damage_amount)


@router.post("/v1/car-rentals/{rental_id}/review")
async def review(rental_id: uuid.UUID, body: ReviewIn, ctx: UserCtx) -> dict[str, Any]:
    return await service.review(ctx, rental_id, body.overall, body.body)
