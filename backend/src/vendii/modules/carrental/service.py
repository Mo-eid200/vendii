"""Car rentals: a rental platform for vehicles, next to buying and selling.

A vehicle listing offered for daily or long-term rent takes bookings. The renter picks the pick-up and return
times, where to pick the car up and where to leave it (one of the owner's points, or delivery to an address where
the owner offers it), with or without a driver, and any extras. The price is worked out here (pricing.py) and is
the price stored on the booking.

One listing can stand for several identical cars (fleet_size). Each held booking holds one of them, and the
database refuses two held bookings of the same car at the same time. The owner can block cars for maintenance.

Owners choose:
  * instant booking (held at once) or booking on request (they accept or decline before it lapses);
  * card, cash or both. Card payments run in test mode only until a payment provider is set up, and nothing here
    moves money: a paid booking records VENDII's fee and what is owed to the owner, so payouts can follow;
  * the cancellation policy (flexible, moderate, strict), the deposit (taken at pick-up), km per day and the fee
    for each extra km, the fuel policy, the late fee, the driver's minimum age and years of licence.

At pick-up the owner's side records the mileage, the fuel and photos, and the renter confirms; the same at return.
Late return and extra kilometres are worked out from those. Either side can report damage or a problem for a set
time after the return; then the rental completes and its payout falls due. The car is "rented" for the booked
time and is free again on its own when that time ends. A company's agents work on the cars they handle; the
company can give a booking a driver from its team. Both sides review each other afterwards.
"""

from __future__ import annotations

import itertools
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import pydantic
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting_int
from vendii.modules.carrental import pricing

RENTABLE_TX = ("rent_short", "rent_long")
HELD = ("awaiting_payment", "confirmed", "active")
OPEN = ("requested", "awaiting_payment", "confirmed")
LIVE_LISTING = ("active", "reserved", "under_offer")
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
MAX_PHOTOS = 16
MAX_POINTS = 20
MAX_EXTRAS = 12
FUEL_LEVELS = range(0, 9)          # eighths of a tank: 0 empty … 8 full

Role = Literal["renter", "host"]

DEFAULT_TERMS: dict[str, Any] = {
    "enabled": True, "fleet_size": 1, "weekly_discount_pct": 0, "monthly_discount_pct": 0, "driver_mode": "none",
    "driver_price_day": None, "delivery_fee": None, "one_way_fee": None, "min_days": 1, "max_days": None,
    "min_driver_age": 21, "min_license_years": 2, "km_per_day": None, "extra_km_fee": None,
    "fuel_policy": "full_to_full", "deposit_amount": None, "cancellation": "moderate", "instant_book": False,
    "payment_methods": ["cash"], "late_fee_hour": None, "notice_hours": 12, "horizon_days": 365, "respond_hours": 12,
    "extras": [], "rules": None, "custom": False,
}

LISTING_SQL = """
SELECT l.id, l.public_code, l.title, l.account_id, l.managed_by_account_id, l.status, l.sector_key,
       l.transaction_type, l.price_amount, l.price_currency, l.price_period, l.country_code, l.deleted_at,
       coalesce(co.timezone, 'UTC') AS timezone
  FROM listing.listings l LEFT JOIN geo.countries co ON co.code = l.country_code
 WHERE l.id = :id
"""

RENTAL_SQL = """
SELECT r.*, lower(r.period) AS starts_at, upper(r.period) AS ends_at,
       l.public_code, l.title, l.account_id AS listing_account_id, l.managed_by_account_id,
       l.price_currency AS listing_currency,
       ra.display_name AS renter_name, ra.handle AS renter_handle, ha.display_name AS host_name, ha.handle AS host_handle,
       pp.name AS pickup_point_name, pp.address AS pickup_point_address, pp.lat AS pickup_lat, pp.lng AS pickup_lng,
       dp.name AS dropoff_point_name, dp.address AS dropoff_point_address,
       du.display_name AS driver_name,
       (SELECT v.storage_key FROM listing.listing_media lm
          JOIN media.variants v ON v.asset_id = lm.asset_id AND v.variant = 'card_640'
         WHERE lm.listing_id = l.id ORDER BY lm.is_cover DESC, lm.position LIMIT 1) AS cover_key
  FROM booking.car_rentals r
  JOIN listing.listings l ON l.id = r.listing_id
  JOIN identity.accounts ra ON ra.id = r.renter_account_id
  JOIN identity.accounts ha ON ha.id = r.host_account_id
  LEFT JOIN booking.car_rental_points pp ON pp.id = r.pickup_point_id
  LEFT JOIN booking.car_rental_points dp ON dp.id = r.dropoff_point_id
  LEFT JOIN identity.accounts du ON du.user_id = r.driver_user_id AND du.kind = 'individual'
"""


# --- request bodies ---------------------------------------------------------------------------------------------

class ExtraIn(pydantic.BaseModel):
    key: str = pydantic.Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    name: str = pydantic.Field(min_length=1, max_length=80)
    price: int = pydantic.Field(ge=0, le=100_000_000)
    per: Literal["day", "trip"] = "day"


PointKind = Literal["office", "airport", "station", "port", "hotel", "other"]


class PointIn(pydantic.BaseModel):
    name: str = pydantic.Field(min_length=1, max_length=120)
    kind: PointKind = "office"
    fee: int | None = pydantic.Field(default=None, ge=0, le=100_000_000)   # charged for each end that uses it
    address: str | None = pydantic.Field(default=None, max_length=300)
    location_id: uuid.UUID | None = None
    lat: float | None = pydantic.Field(default=None, ge=-90, le=90)
    lng: float | None = pydantic.Field(default=None, ge=-180, le=180)
    pickup: bool = True
    dropoff: bool = True


class TermsIn(pydantic.BaseModel):
    enabled: bool = True
    fleet_size: int = pydantic.Field(default=1, ge=1, le=500)
    weekly_discount_pct: int = pydantic.Field(default=0, ge=0, le=90)
    monthly_discount_pct: int = pydantic.Field(default=0, ge=0, le=90)
    driver_mode: Literal["none", "optional", "required"] = "none"
    driver_price_day: int | None = pydantic.Field(default=None, ge=0, le=100_000_000)
    delivery_fee: int | None = pydantic.Field(default=None, ge=0, le=100_000_000)
    one_way_fee: int | None = pydantic.Field(default=None, ge=0, le=100_000_000)
    min_days: int = pydantic.Field(default=1, ge=1, le=365)
    max_days: int | None = pydantic.Field(default=None, ge=1, le=365)
    min_driver_age: int = pydantic.Field(default=21, ge=18, le=99)
    min_license_years: int = pydantic.Field(default=2, ge=0, le=50)
    km_per_day: int | None = pydantic.Field(default=None, ge=1, le=100_000)
    extra_km_fee: int | None = pydantic.Field(default=None, ge=0, le=10_000_000)
    fuel_policy: Literal["full_to_full", "same_to_same", "prepaid"] = "full_to_full"
    deposit_amount: int | None = pydantic.Field(default=None, ge=0, le=10_000_000_000)
    cancellation: Literal["flexible", "moderate", "strict"] = "moderate"
    instant_book: bool = False
    payment_methods: list[Literal["card", "cash"]] = pydantic.Field(default=["cash"], min_length=1, max_length=2)
    late_fee_hour: int | None = pydantic.Field(default=None, ge=0, le=10_000_000)
    notice_hours: int = pydantic.Field(default=12, ge=0, le=720)
    horizon_days: int = pydantic.Field(default=365, ge=30, le=730)
    respond_hours: int = pydantic.Field(default=12, ge=1, le=72)
    extras: list[ExtraIn] = pydantic.Field(default_factory=list, max_length=MAX_EXTRAS)
    rules: str | None = pydantic.Field(default=None, max_length=2000)
    points: list[PointIn] = pydantic.Field(default_factory=list, max_length=MAX_POINTS)


class QuoteIn(pydantic.BaseModel):
    start: datetime
    end: datetime
    with_driver: bool = False
    pickup_point_id: uuid.UUID | None = None
    pickup_address: str | None = pydantic.Field(default=None, max_length=300)
    dropoff_point_id: uuid.UUID | None = None
    dropoff_address: str | None = pydantic.Field(default=None, max_length=300)
    extras: list[str] = pydantic.Field(default_factory=list, max_length=MAX_EXTRAS)


class BookIn(QuoteIn):
    payment_method: Literal["card", "cash"] = "cash"
    driver_age: int | None = pydantic.Field(default=None, ge=16, le=120)
    license_years: int | None = pydantic.Field(default=None, ge=0, le=90)
    note: str | None = pydantic.Field(default=None, max_length=1000)


class CheckIn(pydantic.BaseModel):
    km: int = pydantic.Field(ge=0, le=5_000_000)
    fuel: int = pydantic.Field(ge=0, le=8)          # eighths of a tank
    photo_ids: list[uuid.UUID] = pydantic.Field(default_factory=list, max_length=MAX_PHOTOS)
    note: str | None = pydantic.Field(default=None, max_length=1000)


class BlockIn(pydantic.BaseModel):
    start: datetime
    end: datetime
    unit: int | None = pydantic.Field(default=None, ge=1, le=500)
    reason: str | None = pydantic.Field(default=None, max_length=200)


# --- small helpers ----------------------------------------------------------------------------------------------

def _bad(msg: str, code: str, field: str | None = None) -> ValidationFailed:
    details = {"fields": [{"field": field, "code": code}]} if field else None
    return ValidationFailed(msg, code=code, details=details)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _code() -> str:
    return "CR-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(7))


def _rentable(listing: dict[str, Any]) -> bool:
    return listing["sector_key"] == "vehicles" and listing["transaction_type"] in RENTABLE_TX


def _hosts(listing: dict[str, Any]) -> list[uuid.UUID]:
    out = [listing["account_id"]]
    mgr = listing.get("managed_by_account_id")
    if mgr and mgr not in out:
        out.append(mgr)
    return out


async def _listing(conn: AsyncConnection, listing_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, LISTING_SQL + (" FOR UPDATE OF l" if lock else ""), {"id": listing_id})
    if row is None or row["deleted_at"] is not None:
        raise NotFound("listing not found")
    return dict(row)


async def _can_host(conn: AsyncConnection, ctx: RequestContext, listing: dict[str, Any]) -> bool:
    from vendii.modules.listing.service import _role

    if ctx.actor.account_id is None:
        return False
    try:
        await _role(conn, ctx, listing, "arrange_viewing")
        return True
    except Forbidden:
        return False


async def _host_listing(conn: AsyncConnection, ctx: RequestContext, listing_id: uuid.UUID, *,
                        lock: bool = False) -> dict[str, Any]:
    listing = await _listing(conn, listing_id, lock=lock)
    if not await _can_host(conn, ctx, listing):
        raise Forbidden("you cannot change this listing")
    if not _rentable(listing):
        raise _bad("only vehicles for rent take car rental bookings", "not_for_rent")
    return listing


async def _terms(conn: AsyncConnection, listing_id: uuid.UUID) -> dict[str, Any]:
    row = await db.fetch_one(conn, "SELECT * FROM booking.car_rental_terms WHERE listing_id = :l", {"l": listing_id})
    if row is None:
        return dict(DEFAULT_TERMS)
    out = {k: row[k] for k in DEFAULT_TERMS if k != "custom"}
    out["payment_methods"] = list(row["payment_methods"] or ["cash"])
    out["extras"] = list(row["extras"] or [])
    out["custom"] = True
    return out


async def _points(conn: AsyncConnection, listing_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = await db.fetch_all(conn, """
        SELECT id, name, address, location_id, lat, lng, pickup, dropoff, kind, fee FROM booking.car_rental_points
         WHERE listing_id = :l ORDER BY sort_order, name""", {"l": listing_id})
    return [dict(r) for r in rows]


async def _busy_units(conn: AsyncConnection, listing_id: uuid.UUID, start: datetime, end: datetime, *,
                      exclude: uuid.UUID | None = None) -> tuple[set[int], bool]:
    """Cars of the listing taken between start and end, and whether a block covers every car."""
    rows = await db.fetch_all(conn, """
        SELECT unit FROM booking.car_rentals
         WHERE listing_id = :l AND status IN ('awaiting_payment','confirmed','active') AND unit IS NOT NULL
           AND period && tstzrange(:s, :e, '[)') AND (CAST(:x AS uuid) IS NULL OR id <> :x)
        UNION ALL
        SELECT coalesce(unit, 0) FROM booking.car_rental_blocks
         WHERE listing_id = :l AND period && tstzrange(:s, :e, '[)')""",
        {"l": listing_id, "s": start, "e": end, "x": exclude})
    units = {int(r["unit"]) for r in rows}
    return units - {0}, 0 in units


async def _free_unit(conn: AsyncConnection, listing_id: uuid.UUID, fleet: int, start: datetime, end: datetime, *,
                     exclude: uuid.UUID | None = None) -> int | None:
    taken, all_blocked = await _busy_units(conn, listing_id, start, end, exclude=exclude)
    if all_blocked:
        return None
    return next((u for u in range(1, fleet + 1) if u not in taken), None)


def _public_terms(terms: dict[str, Any]) -> dict[str, Any]:
    keys = ("fleet_size", "weekly_discount_pct", "monthly_discount_pct", "driver_mode", "driver_price_day",
            "delivery_fee", "one_way_fee", "min_days", "max_days", "min_driver_age", "min_license_years",
            "km_per_day", "extra_km_fee", "fuel_policy", "deposit_amount", "cancellation", "instant_book",
            "payment_methods", "late_fee_hour", "notice_hours", "horizon_days", "respond_hours", "rules")
    out = {k: terms[k] for k in keys}
    out["extras"] = [x.__dict__ for x in pricing.parse_extras(terms["extras"])]
    return out


async def _card_open(settings: Settings, ctx: RequestContext) -> bool:
    from vendii.core.platform_settings import test_payments_allowed

    return await test_payments_allowed(settings.is_prod, ctx.actor)


async def _fee_pct(conn: AsyncConnection) -> int:
    return await setting_int(conn, "car_rentals.platform_fee_pct", 10, lo=0, hi=50)


# --- notifications ----------------------------------------------------------------------------------------------

async def _notify(conn: AsyncConnection, accounts: list[uuid.UUID], kind: str, rental: dict[str, Any], *,
                  email: bool = False, extra: dict[str, Any] | None = None) -> None:
    from vendii.config import get_settings
    from vendii.core.logging import log
    from vendii.modules.notify.service import email_account, notify

    params = {"title": rental["title"], "code": rental["code"],
              "dates": f"{_short(rental['starts_at'])} – {_short(rental['ends_at'])}", **(extra or {})}
    link = f"/account/car-rentals?id={rental['id']}"
    for acc in dict.fromkeys(accounts):
        await notify(conn, account_id=acc, kind=kind, title_key=f"notify.{kind}", params=params, link=link)
        if not email:
            continue
        try:  # best effort: a mail that can't go out never undoes the change
            async with conn.begin_nested():
                await email_account(conn, get_settings(), acc, kind, params, link)
        except Exception as exc:
            log.warning("car_rental_email_failed", template=kind, error=str(exc)[:200])


def _short(dt: datetime) -> str:
    return _aware(dt).astimezone(UTC).strftime("%d %b %H:%M UTC")


# --- what the listing page shows ---------------------------------------------------------------------------------

async def public_info(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID,
                      now: datetime | None = None) -> dict[str, Any]:
    """Terms, points, the days the cars are taken (next 90 days), card availability, and the visitor's own booking."""
    now = now or datetime.now(UTC)
    async with db.read_only() as conn:
        listing = await _listing(conn, listing_id)
        if not _rentable(listing):
            return {"available": False, "reason": "not_for_rent"}
        terms = await _terms(conn, listing_id)
        points = await _points(conn, listing_id)
        is_host = await _can_host(conn, ctx, listing)
        rows = await db.fetch_all(conn, """
            SELECT unit, lower(period) AS s, upper(period) AS e FROM booking.car_rentals
             WHERE listing_id = :l AND status IN ('awaiting_payment','confirmed','active') AND upper(period) > :now
               AND lower(period) < :until
            UNION ALL
            SELECT coalesce(unit, 0), lower(period), upper(period) FROM booking.car_rental_blocks
             WHERE listing_id = :l AND upper(period) > :now AND lower(period) < :until
             ORDER BY 2""", {"l": listing_id, "now": now, "until": now + timedelta(days=90)})
        mine = None
        if ctx.actor.account_id is not None and not is_host:
            mid = await db.fetch_val(conn, """
                SELECT id FROM booking.car_rentals WHERE listing_id = :l AND renter_account_id = :a
                   AND status IN ('requested','awaiting_payment','confirmed','active','returned')
                 ORDER BY created_at DESC LIMIT 1""", {"l": listing_id, "a": ctx.actor.account_id})
            if mid is not None:
                mine = await _out(conn, ctx, await _rental(conn, mid))
    fleet = int(terms["fleet_size"])
    busy = full_ranges([(int(r["unit"]), r["s"], r["e"]) for r in rows], fleet)
    out_now = [r for r in rows if r["s"] <= now < r["e"]]
    rented_until = None
    if busy and busy[0][0] <= now:
        rented_until = busy[0][1]
    card = "card" in terms["payment_methods"] and await _card_open(settings, ctx)
    return {
        "available": bool(terms["enabled"]) and listing["status"] in LIVE_LISTING,
        "is_host": is_host,
        "terms": _public_terms(terms),
        "points": [{k: p[k] for k in ("id", "name", "address", "lat", "lng", "pickup", "dropoff", "kind", "fee")}
                   for p in points],
        "price": {"amount": listing["price_amount"], "currency": listing["price_currency"],
                  "period": listing["price_period"],
                  "daily": pricing.daily_rate(listing["price_amount"], listing["price_period"])},
        "busy": [{"start": s, "end": e} for s, e in busy],
        "out_now": len({r["unit"] for r in out_now if r["unit"]}),
        "rented_until": rented_until,
        "payment": {"card": card, "cash": "cash" in terms["payment_methods"], "card_test": card},
        "timezone": listing["timezone"],
        "mine": mine,
    }


def full_ranges(rows: list[tuple[int, datetime, datetime]], fleet: int) -> list[tuple[datetime, datetime]]:
    """Pure: the times when every car of the fleet is taken (a block with unit 0 takes them all), merged."""
    edges = sorted({t for _, s, e in rows for t in (s, e)})
    out: list[tuple[datetime, datetime]] = []
    for a, b in itertools.pairwise(edges):
        units = {u for u, s, e in rows if s < b and e > a}
        if 0 in units or len(units) >= fleet:
            if out and out[-1][1] == a:
                out[-1] = (out[-1][0], b)
            else:
                out.append((a, b))
    return out


# --- the owner's side: terms, points, blocks ------------------------------------------------------------------

async def get_terms(ctx: RequestContext, listing_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.read_only() as conn:
        listing = await _host_listing(conn, ctx, listing_id)
        return await _terms_out(conn, listing, now)


async def _terms_out(conn: AsyncConnection, listing: dict[str, Any], now: datetime) -> dict[str, Any]:
    terms = await _terms(conn, listing["id"])
    blocks = await db.fetch_all(conn, """
        SELECT id, unit, lower(period) AS start, upper(period) AS "end", reason FROM booking.car_rental_blocks
         WHERE listing_id = :l AND upper(period) > :now ORDER BY lower(period)""", {"l": listing["id"], "now": now})
    token = await db.fetch_val(conn, "SELECT ical_token FROM booking.car_rental_terms WHERE listing_id = :l",
                               {"l": listing["id"]})
    return {**_public_terms(terms), "enabled": terms["enabled"], "custom": terms["custom"], "ical_token": token,
            "points": await _points(conn, listing["id"]), "blocks": [dict(b) for b in blocks],
            "price": {"amount": listing["price_amount"], "currency": listing["price_currency"],
                      "period": listing["price_period"]}}


FEED_BACK = timedelta(days=30)
FEED_AHEAD = timedelta(days=548)


async def rotate_ical(ctx: RequestContext, listing_id: uuid.UUID, *, off: bool = False,
                      now: datetime | None = None) -> dict[str, Any]:
    """A new private calendar address for the car (the old one stops working), or none."""
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id, lock=True)
        await db.execute(conn, "INSERT INTO booking.car_rental_terms (listing_id) VALUES (:l) ON CONFLICT DO NOTHING",
                         {"l": listing_id})
        await db.execute(conn, "UPDATE booking.car_rental_terms SET ical_token = :t WHERE listing_id = :l",
                         {"t": None if off else secrets.token_urlsafe(24), "l": listing_id})
        await audit(conn, ctx, action="car_rental.ical", target_type="listing", target_id=listing_id,
                    after={"on": not off})
        return await _terms_out(conn, listing, now)


async def ical(token: str, now: datetime | None = None) -> str:
    """The hours when every car of the listing is taken or blocked. No renter data."""
    import re

    from vendii.modules.listing.rentals import ical_calendar

    now = now or datetime.now(UTC)
    if not re.fullmatch(r"[A-Za-z0-9_-]{24,64}", token):
        raise NotFound("calendar not found")
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, """
            SELECT t.listing_id, t.fleet_size, l.public_code FROM booking.car_rental_terms t
              JOIN listing.listings l ON l.id = t.listing_id
             WHERE t.ical_token = :t AND l.deleted_at IS NULL""", {"t": token})
        if row is None:
            raise NotFound("calendar not found")
        start, end = now - FEED_BACK, now + FEED_AHEAD
        rows = await db.fetch_all(conn, """
            SELECT unit, lower(period) AS s, upper(period) AS e FROM booking.car_rentals
             WHERE listing_id = :l AND status IN ('awaiting_payment','confirmed','active') AND unit IS NOT NULL
               AND period && tstzrange(:s, :e, '[)')
            UNION ALL
            SELECT coalesce(unit, 0), lower(period), upper(period) FROM booking.car_rental_blocks
             WHERE listing_id = :l AND period && tstzrange(:s, :e, '[)')""",
            {"l": row["listing_id"], "s": start, "e": end})
    ranges = full_ranges([(int(r["unit"]), _aware(r["s"]), _aware(r["e"])) for r in rows], int(row["fleet_size"]))
    events = [(f"{row['listing_id']}-{int(a.timestamp())}@vendii", a, b, "Not available") for a, b in ranges]
    return ical_calendar(f"VENDII {row['public_code']}", events, now)


async def put_terms(ctx: RequestContext, listing_id: uuid.UUID, body: TermsIn, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    if body.max_days is not None and body.max_days < body.min_days:
        raise _bad("the longest rental is shorter than the shortest", "max_below_min", "max_days")
    if body.driver_mode != "none" and body.driver_price_day is None:
        raise _bad("set the driver's price per day", "driver_price_required", "driver_price_day")
    keys = [x.key for x in body.extras]
    if len(set(keys)) != len(keys):
        raise _bad("two extras have the same key", "duplicate_extra", "extras")
    if not any(p.pickup for p in body.points) and body.points:
        raise _bad("at least one point has to take pick-ups", "no_pickup_point", "points")
    methods = list(dict.fromkeys(body.payment_methods))
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id, lock=True)
        held = await db.fetch_val(conn, """
            SELECT coalesce(max(unit), 0) FROM booking.car_rentals
             WHERE listing_id = :l AND status IN ('awaiting_payment','confirmed','active')""", {"l": listing_id})
        if int(held or 0) > body.fleet_size:
            raise Conflict("cars beyond this number have bookings; cancel or move them first", code="fleet_in_use")
        for p in body.points:
            if p.location_id and not await db.fetch_val(
                    conn, "SELECT 1 FROM geo.locations WHERE id = :i AND is_active", {"i": p.location_id}):
                raise _bad("unknown location", "bad_location", "points")
        values = body.model_dump(exclude={"points", "extras", "payment_methods"})
        values.update(listing_id=listing_id, extras=db.jsonb([x.model_dump() for x in body.extras]),
                      payment_methods=methods)
        cols = list(values)
        await db.execute(conn, f"""
            INSERT INTO booking.car_rental_terms ({", ".join(cols)})
            VALUES ({", ".join(f"CAST(:{c} AS jsonb)" if c == "extras" else f"CAST(:{c} AS text[])" if c == "payment_methods" else f":{c}" for c in cols)})
            ON CONFLICT (listing_id) DO UPDATE SET {", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c != "listing_id")}""",
            values)
        # Points: keep the ids of points that stay (bookings point at them), add the new, drop the rest.
        existing = {(p["name"], p["address"]): p["id"] for p in await _points(conn, listing_id)}
        keep: list[uuid.UUID] = []
        for i, p in enumerate(body.points):
            pid = existing.get((p.name, p.address))
            args = {"l": listing_id, "n": p.name, "a": p.address, "loc": p.location_id, "lat": p.lat, "lng": p.lng,
                    "pu": p.pickup, "do": p.dropoff, "s": i, "k": p.kind, "f": p.fee}
            if pid is not None and pid not in keep:
                await db.execute(conn, """
                    UPDATE booking.car_rental_points SET location_id = :loc, lat = :lat, lng = :lng, pickup = :pu,
                           dropoff = :do, sort_order = :s, kind = :k, fee = :f WHERE id = :id""", {**args, "id": pid})
            else:
                pid = await db.fetch_val(conn, """
                    INSERT INTO booking.car_rental_points (listing_id, name, address, location_id, lat, lng, pickup,
                                                           dropoff, sort_order, kind, fee)
                    VALUES (:l, :n, :a, :loc, :lat, :lng, :pu, :do, :s, :k, :f) RETURNING id""", args)
            keep.append(pid)
        await db.execute(conn, "DELETE FROM booking.car_rental_points WHERE listing_id = :l AND NOT (id = ANY(:k))",
                         {"l": listing_id, "k": keep})
        await audit(conn, ctx, action="car_rental.terms", target_type="listing", target_id=listing_id,
                    after={"enabled": body.enabled, "fleet": body.fleet_size, "instant": body.instant_book,
                           "payment": methods, "points": len(body.points)})
        from vendii.modules.listing.service import show_in_search

        await show_in_search(conn, listing_id)
        return await _terms_out(conn, listing, now)


async def add_block(ctx: RequestContext, listing_id: uuid.UUID, body: BlockIn, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    start, end = _aware(body.start), _aware(body.end)
    if end <= start:
        raise _bad("the end is before the start", "bad_period", "end")
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id, lock=True)
        terms = await _terms(conn, listing_id)
        if body.unit is not None and body.unit > int(terms["fleet_size"]):
            raise _bad("no such car in this listing", "bad_unit", "unit")
        clash = await db.fetch_val(conn, """
            SELECT count(*) FROM booking.car_rentals
             WHERE listing_id = :l AND status IN ('awaiting_payment','confirmed','active')
               AND period && tstzrange(:s, :e, '[)') AND (CAST(:u AS smallint) IS NULL OR unit = :u)""",
            {"l": listing_id, "s": start, "e": end, "u": body.unit})
        if clash:
            raise Conflict("a booking holds this car at that time", code="block_overlaps_booking")
        await db.execute(conn, """
            INSERT INTO booking.car_rental_blocks (listing_id, unit, period, reason, created_by)
            VALUES (:l, :u, tstzrange(:s, :e, '[)'), :r, :by)""",
            {"l": listing_id, "u": body.unit, "s": start, "e": end, "r": (body.reason or "").strip() or None,
             "by": ctx.actor.user_id})
        return await _terms_out(conn, listing, now)


async def remove_block(ctx: RequestContext, listing_id: uuid.UUID, block_id: uuid.UUID,
                       now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id, lock=True)
        await db.execute(conn, "DELETE FROM booking.car_rental_blocks WHERE id = :b AND listing_id = :l",
                         {"b": block_id, "l": listing_id})
        return await _terms_out(conn, listing, now)


# --- quotes and bookings ------------------------------------------------------------------------------------------

class _Plan(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(arbitrary_types_allowed=True)
    start: datetime
    end: datetime
    days: int
    with_driver: bool
    delivery: bool
    collection: bool
    one_way: bool
    quote: dict[str, Any]


async def _plan(conn: AsyncConnection, listing: dict[str, Any], terms: dict[str, Any], body: QuoteIn,
                now: datetime) -> _Plan:
    start, end = _aware(body.start), _aware(body.end)
    if end <= start:
        raise _bad("the return is before the pick-up", "bad_period", "end")
    if start < now + timedelta(hours=int(terms["notice_hours"])):
        raise _bad("this owner needs more notice before pick-up", "too_soon", "start")
    if start > now + timedelta(days=int(terms["horizon_days"])):
        raise _bad("that's too far ahead for this car", "too_far", "start")
    days = pricing.rental_days(start, end)
    if days < int(terms["min_days"]):
        raise _bad("shorter than this owner rents", "too_short", "end")
    if terms["max_days"] and days > int(terms["max_days"]):
        raise _bad("longer than this owner rents", "too_long", "end")
    daily = pricing.daily_rate(listing["price_amount"], listing["price_period"])
    if daily is None:
        raise NotAvailable("this car has no price yet", code="no_price")
    mode = terms["driver_mode"]
    with_driver = True if mode == "required" else (bool(body.with_driver) if mode == "optional" else False)
    points = {p["id"]: p for p in await _points(conn, listing["id"])}
    delivery_on = terms["delivery_fee"] is not None
    pickup_addr = (body.pickup_address or "").strip() or None
    dropoff_addr = (body.dropoff_address or "").strip() or None
    if body.pickup_point_id is not None:
        p = points.get(body.pickup_point_id)
        if p is None or not p["pickup"]:
            raise _bad("pick the car up at one of this owner's points", "bad_pickup", "pickup_point_id")
        pickup_addr = None
    elif pickup_addr is not None:
        if not delivery_on:
            raise _bad("this owner doesn't deliver to an address", "no_delivery", "pickup_address")
    elif points and any(p["pickup"] for p in points.values()):
        raise _bad("choose where to pick the car up", "pickup_required", "pickup_point_id")
    if body.dropoff_point_id is not None:
        d = points.get(body.dropoff_point_id)
        if d is None or not d["dropoff"]:
            raise _bad("return the car at one of this owner's points", "bad_dropoff", "dropoff_point_id")
        dropoff_addr = None
    elif dropoff_addr is not None and not delivery_on:
        raise _bad("this owner doesn't collect from an address", "no_delivery", "dropoff_address")
    one_way = body.dropoff_point_id is not None and body.dropoff_point_id != body.pickup_point_id
    if one_way and terms["one_way_fee"] is None:
        raise _bad("return the car where you picked it up", "one_way_unavailable", "dropoff_point_id")
    known = {x.key for x in pricing.parse_extras(terms["extras"])}
    unknown = [k for k in body.extras if k not in known]
    if unknown:
        raise _bad("an extra isn't offered", "bad_extra", "extras")
    # Airport, station and other point fees: once for the pick-up and once for the return (the same point when
    # the renter returns where they picked up and no other return point was chosen).
    back_id = body.dropoff_point_id if body.dropoff_point_id is not None else (
        body.pickup_point_id if dropoff_addr is None else None)
    point_fees = sum(int(points[pid]["fee"] or 0) for pid in (body.pickup_point_id, back_id)
                     if pid is not None and pid in points)
    q = pricing.quote(daily=daily, days=days, terms=terms, with_driver=with_driver, delivery=pickup_addr is not None,
                      collection=dropoff_addr is not None, one_way=one_way, extras=list(dict.fromkeys(body.extras)),
                      point_fees=point_fees)
    return _Plan(start=start, end=end, days=days, with_driver=with_driver, delivery=pickup_addr is not None,
                 collection=dropoff_addr is not None, one_way=one_way, quote=q.as_dict())


async def make_quote(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, body: QuoteIn,
                     now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.read_only() as conn:
        listing = await _listing(conn, listing_id)
        if not _rentable(listing):
            raise NotAvailable("this listing isn't for rent", code="not_for_rent")
        terms = await _terms(conn, listing_id)
        plan = await _plan(conn, listing, terms, body, now)
        free = await _free_unit(conn, listing_id, int(terms["fleet_size"]), plan.start, plan.end)
    return {"available": free is not None, "currency": listing["price_currency"], "with_driver": plan.with_driver,
            "one_way_trip": plan.one_way, **plan.quote,
            "instant": bool(terms["instant_book"]), "cancellation": terms["cancellation"]}


async def book(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, body: BookIn,
               now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    renter = ctx.actor.require_account()
    note = (body.note or "").strip() or None
    card_open = await _card_open(settings, ctx) if body.payment_method == "card" else False
    async with db.transaction(ctx) as conn:
        listing = await _listing(conn, listing_id, lock=True)
        if not _rentable(listing):
            raise NotAvailable("this listing isn't for rent", code="not_for_rent")
        if listing["status"] not in LIVE_LISTING:
            raise NotAvailable("this car isn't taking bookings now", code="listing_closed")
        terms = await _terms(conn, listing_id)
        if not terms["enabled"]:
            raise NotAvailable("this owner isn't taking bookings now", code="bookings_paused")
        if renter in _hosts(listing) or await _can_host(conn, ctx, listing):
            raise _bad("this is your own car", "own_listing")
        if body.payment_method not in terms["payment_methods"]:
            raise _bad("this owner doesn't take that payment", "payment_not_accepted", "payment_method")
        if body.payment_method == "card" and not card_open:
            from vendii.modules.promotions.payments import payments_unavailable

            raise payments_unavailable()
        plan = await _plan(conn, listing, terms, body, now)
        if not plan.with_driver:
            if body.driver_age is None or body.driver_age < int(terms["min_driver_age"]):
                raise _bad(f"the driver has to be at least {terms['min_driver_age']}", "driver_too_young", "driver_age")
            if body.license_years is None or body.license_years < int(terms["min_license_years"]):
                raise _bad(f"the driver needs {terms['min_license_years']} years of licence", "license_too_new",
                           "license_years")
        open_mine = await db.fetch_val(conn, """
            SELECT count(*) FROM booking.car_rentals WHERE renter_account_id = :a AND status = 'requested'""", {"a": renter})
        if int(open_mine or 0) >= 5:
            raise Conflict("you have too many open requests; wait for answers first", code="too_many_requests")
        fleet = int(terms["fleet_size"])
        unit = await _free_unit(conn, listing_id, fleet, plan.start, plan.end)
        if unit is None:
            raise Conflict("no car is free at that time", code="not_available")
        instant = bool(terms["instant_book"])
        if instant:
            status = "awaiting_payment" if body.payment_method == "card" else "confirmed"
        else:
            status, unit = "requested", None
        pay_minutes = await setting_int(conn, "car_rentals.payment_minutes", 30, lo=10, hi=1440)
        respond_by = min(now + timedelta(hours=int(terms["respond_hours"])), plan.start) if not instant else None
        payment_by = (now + timedelta(minutes=pay_minutes)) if status == "awaiting_payment" else None
        total = int(plan.quote["total"])
        fee = pricing.platform_fee(total, float(await _fee_pct(conn)))
        try:
            async with conn.begin_nested():
                rid = await db.fetch_val(conn, """
                    INSERT INTO booking.car_rentals
                      (code, listing_id, unit, host_account_id, renter_account_id, renter_user_id, period, days,
                       pickup_point_id, pickup_address, dropoff_point_id, dropoff_address, with_driver, extras, quote,
                       currency, total, deposit, payment_method, platform_fee, payout_amount, status, respond_by,
                       payment_by, driver_age, license_years, note)
                    VALUES (:code, :l, :unit, :host, :renter, :ru, tstzrange(:s, :e, '[)'), :days, :pp, :pa, :dp, :da,
                            :wd, CAST(:extras AS jsonb), CAST(:quote AS jsonb), :cur, :total, :deposit, :pm, :fee,
                            :payout, :status, :rb, :pb, :age, :lic, :note)
                    RETURNING id""",
                    {"code": _code(), "l": listing_id, "unit": unit, "host": listing["account_id"], "renter": renter,
                     "ru": ctx.actor.user_id, "s": plan.start, "e": plan.end, "days": plan.days,
                     "pp": body.pickup_point_id, "pa": (body.pickup_address or "").strip() or None if plan.delivery else None,
                     "dp": body.dropoff_point_id, "da": (body.dropoff_address or "").strip() or None if plan.collection else None,
                     "wd": plan.with_driver, "extras": db.jsonb(plan.quote["extras"]), "quote": db.jsonb(plan.quote),
                     "cur": listing["price_currency"], "total": total, "deposit": int(plan.quote["deposit"]),
                     "pm": body.payment_method, "fee": fee, "payout": total - fee, "status": status,
                     "rb": respond_by, "pb": payment_by, "age": None if plan.with_driver else body.driver_age,
                     "lic": None if plan.with_driver else body.license_years, "note": note})
        except DBAPIError as exc:  # two bookings for the last free car at once: the constraint lets one through
            if "ex_car_rental_unit" in str(exc):
                raise Conflict("that car was just booked; pick other times", code="not_available") from None
            raise
        await audit(conn, ctx, action="car_rental.book", target_type="listing", target_id=listing_id,
                    after={"rental_id": str(rid), "status": status, "days": plan.days, "total": total,
                           "payment": body.payment_method})
        rental = await _rental(conn, rid)
        if status == "requested":
            await _notify(conn, _hosts(listing), "car_rental_requested", rental, email=True)
        else:
            await _notify(conn, _hosts(listing), "car_rental_booked", rental, email=True)
            if status == "confirmed":
                await _notify(conn, [renter], "car_rental_confirmed", rental, email=True)
        if status != "requested":
            from vendii.modules.listing.service import show_in_search

            await show_in_search(conn, listing_id)
        await _ledger(conn, rental["id"], now)
        return await _out(conn, ctx, rental)


async def _ledger(conn: AsyncConnection, rental_id: uuid.UUID, now: datetime | None = None) -> None:
    """Keep the booking's row in the payments ledger in step (what the owner gets or owes, and when)."""
    from vendii.config import get_settings
    from vendii.modules.payouts.service import sync_car_rental

    await sync_car_rental(conn, get_settings(), rental_id, now)


# --- reading bookings ---------------------------------------------------------------------------------------------

async def _rental(conn: AsyncConnection, rental_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, RENTAL_SQL + " WHERE r.id = :id" + (" FOR UPDATE OF r" if lock else ""),
                             {"id": rental_id})
    if row is None:
        raise NotFound("rental not found")
    return dict(row)


def _listing_of(rental: dict[str, Any]) -> dict[str, Any]:
    return {"id": rental["listing_id"], "account_id": rental["listing_account_id"],
            "managed_by_account_id": rental["managed_by_account_id"]}


async def _side(conn: AsyncConnection, ctx: RequestContext, rental: dict[str, Any]) -> Role:
    if ctx.actor.account_id is not None and ctx.actor.account_id == rental["renter_account_id"]:
        return "renter"
    if await _can_host(conn, ctx, _listing_of(rental)):
        return "host"
    if ctx.actor.user_id is not None and rental.get("driver_user_id") == ctx.actor.user_id:
        return "host"
    raise NotFound("rental not found")


async def _out(conn: AsyncConnection, ctx: RequestContext, r: dict[str, Any]) -> dict[str, Any]:
    from vendii.config import get_settings
    from vendii.modules.media.service import public_url

    try:
        side: str = await _side(conn, ctx, r)
    except NotFound:
        side = "guest"
    host_side = side == "host"
    now = datetime.now(UTC)
    actions: list[str] = []
    st = r["status"]
    if host_side:
        if st == "requested":
            actions += ["accept", "decline"]
        if st in ("awaiting_payment", "confirmed"):
            actions.append("cancel")
        if st == "confirmed" and (r["payment_method"] == "cash" or r["payment_status"] == "paid"):
            actions.append("pickup")
        if st in ("confirmed", "active") and r["with_driver"]:
            actions.append("assign_driver")
        if st == "active":
            actions.append("return")
    elif side == "renter":
        if st in OPEN:
            actions.append("cancel")
        if st == "awaiting_payment" and r["payment_method"] == "card":
            actions.append("pay")
        if r["pickup_check"] and not (r["pickup_check"] or {}).get("renter_ok"):
            actions.append("confirm_pickup")
        if r["return_check"] and not (r["return_check"] or {}).get("renter_ok"):
            actions.append("confirm_return")
    if st == "returned" and r["dispute_until"] and r["dispute_until"] > now and side in ("renter", "host"):
        actions.append("dispute")
    if st in ("returned", "completed") and side in ("renter", "host"):
        reviewed = await db.fetch_val(conn, "SELECT 1 FROM reputation.reviews WHERE car_rental_id = :r "
                                            "AND reviewer_account_id = :a", {"r": r["id"], "a": ctx.actor.account_id})
        if not reviewed:
            actions.append("review")
    cover = public_url(get_settings(), r["cover_key"]) if r.get("cover_key") else None
    refund_now = None
    if side == "renter" and st in OPEN and r["payment_status"] == "paid":
        refund_now = pricing.refund(await _policy(conn, r["listing_id"]), int(r["total"]), now, r["starts_at"])
    return {
        "id": r["id"], "code": r["code"], "status": st, "role": side,
        "listing": {"id": r["listing_id"], "code": r["public_code"], "title": r["title"], "cover": cover},
        "unit": r["unit"], "start": r["starts_at"], "end": r["ends_at"], "days": r["days"],
        "pickup": {"point_id": r["pickup_point_id"], "name": r["pickup_point_name"],
                   "address": r["pickup_address"] or r["pickup_point_address"], "delivery": bool(r["pickup_address"])},
        "dropoff": {"point_id": r["dropoff_point_id"], "name": r["dropoff_point_name"],
                    "address": r["dropoff_address"] or r["dropoff_point_address"], "collection": bool(r["dropoff_address"])},
        "with_driver": r["with_driver"], "driver": {"user_id": r["driver_user_id"], "name": r["driver_name"]}
        if r["driver_user_id"] else None,
        "quote": r["quote"], "currency": r["currency"], "total": r["total"], "deposit": r["deposit"],
        "payment": {"method": r["payment_method"], "status": r["payment_status"], "test": r["paid_test"],
                    "pay_by": r["payment_by"], "refund": r["refund_amount"]},
        "fees": {"late": r["late_fee"], "extra_km": r["extra_km_fee"], "damage": r["damage_amount"]},
        "payout": {"amount": r["payout_amount"], "fee": r["platform_fee"], "status": r["payout_status"]}
        if host_side else None,
        "renter": {"id": r["renter_account_id"], "name": r["renter_name"], "handle": r["renter_handle"],
                   "driver_age": r["driver_age"], "license_years": r["license_years"]},
        "host": {"id": r["host_account_id"], "name": r["host_name"], "handle": r["host_handle"]},
        "note": r["note"], "respond_by": r["respond_by"],
        "pickup_check": _check_out(r["pickup_check"]), "return_check": _check_out(r["return_check"]),
        "dispute_until": r["dispute_until"], "dispute_note": r["dispute_note"] if side != "guest" else None,
        "closed_reason": r["closed_reason"], "cancelled_by": r["cancelled_by"],
        "refund_if_cancelled": refund_now, "actions": actions, "created_at": r["created_at"],
    }


def _check_out(c: dict[str, Any] | None) -> dict[str, Any] | None:
    if not c:
        return None
    return {k: c.get(k) for k in ("km", "fuel", "note", "at", "renter_ok", "renter_ok_at", "photos")}


async def _policy(conn: AsyncConnection, listing_id: uuid.UUID) -> str:
    return str(await db.fetch_val(conn, "SELECT cancellation FROM booking.car_rental_terms WHERE listing_id = :l",
                                  {"l": listing_id}) or "moderate")


async def get(ctx: RequestContext, rental_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        r = await _rental(conn, rental_id)
        await _side(conn, ctx, r)
        return await _out(conn, ctx, r)


async def mine(ctx: RequestContext, *, role: Role, scope: Literal["upcoming", "past"] = "upcoming",
               limit: int = 50, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    me = ctx.actor.require_account()
    upcoming = "(r.status IN ('requested','awaiting_payment','confirmed','active','returned','disputed') AND upper(r.period) > CAST(:now AS timestamptz) - interval '3 days')"
    when = upcoming if scope == "upcoming" else f"NOT {upcoming}"
    async with db.read_only() as conn:
        if role == "renter":
            who = "r.renter_account_id = :me"
        else:
            # The account's own cars, cars it manages, and bookings where the user is the driver; a company's
            # agents see the cars they handle (the same rule as their listings).
            who = ("(r.host_account_id = :me OR l.managed_by_account_id = :me "
                   "OR (CAST(:u AS uuid) IS NOT NULL AND r.driver_user_id = :u))")
        rows = await db.fetch_all(conn, RENTAL_SQL + f"""
             WHERE {who} AND {when}
             ORDER BY lower(r.period) {"ASC" if scope == "upcoming" else "DESC"} LIMIT :lim""",
            {"me": me, "u": ctx.actor.user_id, "now": now, "lim": limit})
        items = []
        for r in rows:
            if role == "host" and r["driver_user_id"] != ctx.actor.user_id and not await _can_host(conn, ctx, _listing_of(dict(r))):
                continue
            items.append(await _out(conn, ctx, dict(r)))
    return {"items": items}


# --- the owner answers -------------------------------------------------------------------------------------------

async def _host_rental(conn: AsyncConnection, ctx: RequestContext, rental_id: uuid.UUID) -> dict[str, Any]:
    r = await _rental(conn, rental_id, lock=True)
    if not await _can_host(conn, ctx, _listing_of(r)):
        if ctx.actor.account_id == r["renter_account_id"]:
            raise Forbidden("only the owner's side can do this")
        raise NotFound("rental not found")
    return r


async def accept(settings: Settings, ctx: RequestContext, rental_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _host_rental(conn, ctx, rental_id)
        if r["status"] != "requested":
            raise Conflict("this request isn't open any more", code="rental_closed")
        if r["starts_at"] <= now:
            raise Conflict("the pick-up time has passed", code="time_passed")
        await _listing(conn, r["listing_id"], lock=True)
        terms = await _terms(conn, r["listing_id"])
        unit = await _free_unit(conn, r["listing_id"], int(terms["fleet_size"]), r["starts_at"], r["ends_at"])
        if unit is None:
            raise Conflict("no car is free at that time any more", code="not_available")
        card = r["payment_method"] == "card"
        pay_minutes = await setting_int(conn, "car_rentals.payment_minutes", 30, lo=10, hi=1440)
        # A renter who booked on request gets a day to pay (never past pick-up), not half an hour.
        pay_by = min(now + timedelta(minutes=max(pay_minutes, 24 * 60)), r["starts_at"]) if card else None
        await db.execute(conn, """
            UPDATE booking.car_rentals SET status = :st, unit = :u, payment_by = :pb, respond_by = NULL WHERE id = :id""",
            {"st": "awaiting_payment" if card else "confirmed", "u": unit, "pb": pay_by, "id": rental_id})
        await audit(conn, ctx, action="car_rental.accept", target_type="car_rental", target_id=rental_id,
                    after={"unit": unit})
        # Requests for the same times that no car can serve any more are declined now, so nobody waits on them.
        others = await db.fetch_all(conn, """
            SELECT id, lower(period) AS s, upper(period) AS e FROM booking.car_rentals
             WHERE listing_id = :l AND status = 'requested' AND id <> :id AND period && tstzrange(:s, :e, '[)')""",
            {"l": r["listing_id"], "id": rental_id, "s": r["starts_at"], "e": r["ends_at"]})
        for o in others:
            if await _free_unit(conn, r["listing_id"], int(terms["fleet_size"]), o["s"], o["e"]) is None:
                await db.execute(conn, "UPDATE booking.car_rentals SET status = 'declined', closed_reason = 'dates_taken' "
                                       "WHERE id = :id", {"id": o["id"]})
                other = await _rental(conn, o["id"])
                await _notify(conn, [other["renter_account_id"]], "car_rental_declined", other, email=True)
        r = await _rental(conn, rental_id)
        await _notify(conn, [r["renter_account_id"]],
                      "car_rental_accepted_pay" if card else "car_rental_confirmed", r, email=True)
        from vendii.modules.listing.service import show_in_search

        await show_in_search(conn, r["listing_id"])
        await _ledger(conn, r["id"], now)
        return await _out(conn, ctx, r)


async def decline(ctx: RequestContext, rental_id: uuid.UUID, reason: str | None) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        r = await _host_rental(conn, ctx, rental_id)
        if r["status"] != "requested":
            raise Conflict("this request isn't open any more", code="rental_closed")
        await db.execute(conn, "UPDATE booking.car_rentals SET status = 'declined', closed_reason = :why, respond_by = NULL "
                               "WHERE id = :id", {"id": rental_id, "why": (reason or "").strip()[:500] or None})
        await audit(conn, ctx, action="car_rental.decline", target_type="car_rental", target_id=rental_id)
        r = await _rental(conn, rental_id)
        await _notify(conn, [r["renter_account_id"]], "car_rental_declined", r, email=True)
        await _ledger(conn, r["id"], None)
        return await _out(conn, ctx, r)


async def cancel(ctx: RequestContext, rental_id: uuid.UUID, reason: str | None, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _rental(conn, rental_id, lock=True)
        side = await _side(conn, ctx, r)
        if side == "host" and not await _can_host(conn, ctx, _listing_of(r)):
            raise Forbidden("only the owner's side can cancel")
        if r["status"] not in OPEN:
            raise Conflict("this rental can't be cancelled any more", code="rental_closed")
        paid = int(r["total"]) if r["payment_status"] == "paid" else 0
        back = pricing.refund(await _policy(conn, r["listing_id"]), paid, now, r["starts_at"], by=side)
        kept = paid - back
        fee = pricing.platform_fee(kept, float(await _fee_pct(conn))) if kept else 0
        await db.execute(conn, """
            UPDATE booking.car_rentals
               SET status = 'cancelled', cancelled_by = :by, closed_reason = :why, refund_amount = :back,
                   payment_status = CASE WHEN :paid = 0 THEN payment_status WHEN :back >= :paid THEN 'refunded'
                                         WHEN :back > 0 THEN 'partly_refunded' ELSE payment_status END,
                   platform_fee = :fee, payout_amount = :kept - :fee,
                   payout_status = CASE WHEN :kept > 0 THEN 'due' ELSE 'cancelled' END,
                   respond_by = NULL, payment_by = NULL
             WHERE id = :id""",
            {"id": rental_id, "by": side, "why": (reason or "").strip()[:500] or None, "back": back, "paid": paid,
             "fee": fee, "kept": kept})
        await audit(conn, ctx, action="car_rental.cancel", target_type="car_rental", target_id=rental_id,
                    after={"by": side, "refund": back})
        r = await _rental(conn, rental_id)
        to = [r["renter_account_id"]] if side == "host" else _hosts(_listing_of(r) | {"account_id": r["listing_account_id"]})
        await _notify(conn, to, "car_rental_cancelled", r, email=True)
        from vendii.modules.listing.service import show_in_search

        await show_in_search(conn, r["listing_id"])
        await _ledger(conn, r["id"], now)
        return await _out(conn, ctx, r)


async def pay_test(settings: Settings, ctx: RequestContext, rental_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    """Card payment in test mode: no money moves. Only where test payments are allowed (never for customers on the
    live site until the owner opens them); a real provider replaces this once it is set up."""
    now = now or datetime.now(UTC)
    if not await _card_open(settings, ctx):
        from vendii.modules.promotions.payments import payments_unavailable

        raise payments_unavailable()
    async with db.transaction(ctx) as conn:
        r = await _rental(conn, rental_id, lock=True)
        if ctx.actor.account_id != r["renter_account_id"]:
            raise NotFound("rental not found")
        if r["status"] != "awaiting_payment" or r["payment_method"] != "card":
            raise Conflict("nothing to pay on this rental", code="nothing_to_pay")
        if r["payment_by"] and r["payment_by"] < now:
            raise Conflict("the time to pay ran out; book again", code="payment_expired")
        await db.execute(conn, """
            UPDATE booking.car_rentals SET status = 'confirmed', payment_status = 'paid', paid_test = true,
                   paid_at = :now, payout_status = 'held', payment_by = NULL WHERE id = :id""", {"id": rental_id, "now": now})
        await audit(conn, ctx, action="car_rental.pay_test", target_type="car_rental", target_id=rental_id,
                    after={"total": r["total"]})
        r = await _rental(conn, rental_id)
        await _notify(conn, [r["renter_account_id"]], "car_rental_confirmed", r, email=True)
        await _notify(conn, [r["listing_account_id"]], "car_rental_paid", r)
        await _ledger(conn, r["id"], now)
        return await _out(conn, ctx, r)


# --- pick-up, return, driver, problems, reviews -------------------------------------------------------------------

async def _photos(conn: AsyncConnection, ctx: RequestContext, ids: list[uuid.UUID]) -> list[str]:
    ids = list(dict.fromkeys(ids))
    if not ids:
        return []
    ok = await db.fetch_all(conn, """
        SELECT id FROM media.assets WHERE id = ANY(:ids) AND kind = 'image' AND status IN ('processing','ready')
           AND owner_account_id = :a""", {"ids": ids, "a": ctx.actor.account_id})
    if len(ok) != len(ids):
        raise _bad("some photos are missing, not yours, or not uploaded", "bad_media", "photo_ids")
    return [str(i) for i in ids]


async def pickup(ctx: RequestContext, rental_id: uuid.UUID, body: CheckIn, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _host_rental(conn, ctx, rental_id)
        if r["status"] != "confirmed":
            raise Conflict("this rental isn't ready for pick-up", code="not_ready")
        if r["payment_method"] == "card" and r["payment_status"] != "paid":
            raise Conflict("the renter hasn't paid yet", code="not_paid")
        if now < r["starts_at"] - timedelta(hours=24):
            raise Conflict("pick-up opens a day before the booked time", code="too_early")
        check = {"km": body.km, "fuel": body.fuel, "photos": await _photos(conn, ctx, body.photo_ids),
                 "note": (body.note or "").strip() or None, "at": now.isoformat(), "by": str(ctx.actor.user_id),
                 "renter_ok": False}
        await db.execute(conn, "UPDATE booking.car_rentals SET status = 'active', pickup_check = CAST(:c AS jsonb) "
                               "WHERE id = :id", {"id": rental_id, "c": db.jsonb(check)})
        await audit(conn, ctx, action="car_rental.pickup", target_type="car_rental", target_id=rental_id,
                    after={"km": body.km, "fuel": body.fuel})
        r = await _rental(conn, rental_id)
        await _notify(conn, [r["renter_account_id"]], "car_rental_picked_up", r)
        from vendii.modules.listing.service import show_in_search

        await show_in_search(conn, r["listing_id"])
        await _ledger(conn, r["id"], now)
        return await _out(conn, ctx, r)


async def return_car(ctx: RequestContext, rental_id: uuid.UUID, body: CheckIn, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _host_rental(conn, ctx, rental_id)
        if r["status"] != "active":
            raise Conflict("this car isn't out on this rental", code="not_active")
        start_km = int((r["pickup_check"] or {}).get("km") or 0)
        if body.km < start_km:
            raise _bad("the mileage is lower than at pick-up", "km_below_pickup", "km")
        terms = await _terms(conn, r["listing_id"])
        quote = r["quote"] or {}
        late = pricing.late_fee(r["ends_at"], now, per_hour=terms["late_fee_hour"], daily=int(quote.get("daily") or 0))
        km_fee = pricing.extra_km(body.km - start_km, quote.get("km_included"), terms["extra_km_fee"])
        hours = await setting_int(conn, "car_rentals.dispute_hours", 48, lo=12, hi=168)
        check = {"km": body.km, "fuel": body.fuel, "photos": await _photos(conn, ctx, body.photo_ids),
                 "note": (body.note or "").strip() or None, "at": now.isoformat(), "by": str(ctx.actor.user_id),
                 "renter_ok": False, "driven": body.km - start_km}
        await db.execute(conn, """
            UPDATE booking.car_rentals SET status = 'returned', return_check = CAST(:c AS jsonb), late_fee = :late,
                   extra_km_fee = :km, dispute_until = :du WHERE id = :id""",
            {"id": rental_id, "c": db.jsonb(check), "late": late, "km": km_fee, "du": now + timedelta(hours=hours)})
        await audit(conn, ctx, action="car_rental.return", target_type="car_rental", target_id=rental_id,
                    after={"km": body.km, "late_fee": late, "extra_km_fee": km_fee})
        r = await _rental(conn, rental_id)
        await _notify(conn, [r["renter_account_id"]], "car_rental_returned", r)
        from vendii.modules.listing.service import show_in_search

        await show_in_search(conn, r["listing_id"])
        await _ledger(conn, r["id"], now)
        return await _out(conn, ctx, r)


async def confirm_check(ctx: RequestContext, rental_id: uuid.UUID, which: Literal["pickup", "return"],
                        now: datetime | None = None) -> dict[str, Any]:
    """The renter agrees with what the owner's side recorded (mileage, fuel, photos)."""
    now = now or datetime.now(UTC)
    col = "pickup_check" if which == "pickup" else "return_check"
    async with db.transaction(ctx) as conn:
        r = await _rental(conn, rental_id, lock=True)
        if ctx.actor.account_id != r["renter_account_id"]:
            raise NotFound("rental not found")
        if not r[col]:
            raise Conflict("nothing recorded yet", code="nothing_recorded")
        await db.execute(conn, f"""
            UPDATE booking.car_rentals SET {col} = {col} || jsonb_build_object('renter_ok', true, 'renter_ok_at', CAST(:at AS text))
             WHERE id = :id""", {"id": rental_id, "at": now.isoformat()})
        return await _out(conn, ctx, await _rental(conn, rental_id))


async def assign_driver(ctx: RequestContext, rental_id: uuid.UUID, user_id: uuid.UUID | None) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        r = await _host_rental(conn, ctx, rental_id)
        if not r["with_driver"]:
            raise _bad("this rental is without a driver", "no_driver_booked")
        if r["status"] not in ("confirmed", "active", "awaiting_payment"):
            raise Conflict("this rental is closed", code="rental_closed")
        if user_id is not None:
            allowed = await db.fetch_val(conn, """
                SELECT 1 FROM identity.accounts a
                 WHERE a.id = :host AND (a.user_id = :u OR EXISTS (
                       SELECT 1 FROM identity.organization_members m WHERE m.organization_id = a.organization_id
                          AND m.user_id = :u AND m.removed_at IS NULL))""", {"host": r["listing_account_id"], "u": user_id})
            if not allowed:
                raise _bad("pick someone in your team", "bad_driver", "user_id")
        await db.execute(conn, "UPDATE booking.car_rentals SET driver_user_id = :u WHERE id = :id",
                         {"u": user_id, "id": rental_id})
        await audit(conn, ctx, action="car_rental.driver", target_type="car_rental", target_id=rental_id,
                    after={"driver": str(user_id or "")})
        r = await _rental(conn, rental_id)
        if user_id is not None:
            acc = await db.fetch_val(conn, "SELECT id FROM identity.accounts WHERE user_id = :u AND kind = 'individual'",
                                     {"u": user_id})
            if acc is not None:
                await _notify(conn, [acc], "car_rental_driver", r)
        return await _out(conn, ctx, r)


async def dispute(ctx: RequestContext, rental_id: uuid.UUID, note: str, amount: int | None,
                  now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    text = (note or "").strip()
    if len(text) < 10:
        raise _bad("say what happened in a few words", "note_required", "note")
    async with db.transaction(ctx) as conn:
        r = await _rental(conn, rental_id, lock=True)
        side = await _side(conn, ctx, r)
        if r["status"] != "returned" or not r["dispute_until"] or r["dispute_until"] <= now:
            raise Conflict("problems can be reported only shortly after the return", code="dispute_closed")
        await db.execute(conn, """
            UPDATE booking.car_rentals SET status = 'disputed', dispute_note = :n, damage_amount = :amt WHERE id = :id""",
            {"id": rental_id, "n": f"[{side}] {text}"[:2000], "amt": amount if side == "host" else r["damage_amount"]})
        await audit(conn, ctx, action="car_rental.dispute", target_type="car_rental", target_id=rental_id,
                    after={"by": side, "amount": amount})
        r = await _rental(conn, rental_id)
        other = [r["listing_account_id"]] if side == "renter" else [r["renter_account_id"]]
        await _notify(conn, other, "car_rental_disputed", r, email=True)
        await _ledger(conn, r["id"], now)
        return await _out(conn, ctx, r)


async def _publish_reviews(conn: AsyncConnection, ids: list[uuid.UUID]) -> int:
    from vendii.modules.notify.service import notify
    from vendii.modules.reputation.service import recompute

    rows = await db.fetch_all(conn, """
        UPDATE reputation.reviews r SET status = 'published' FROM booking.car_rentals cr
         WHERE r.id = ANY(:ids) AND r.status = 'pending' AND cr.id = r.car_rental_id
        RETURNING r.subject_account_id, r.subject_role, cr.code, cr.id AS rental_id""", {"ids": ids})
    for r in rows:
        await recompute(conn, r["subject_account_id"], r["subject_role"])
        await notify(conn, account_id=r["subject_account_id"], kind="review_published",
                     title_key="notify.review_published", params={"code": r["code"]},
                     link=f"/account/car-rentals?id={r['rental_id']}")
    return len(rows)


async def review(ctx: RequestContext, rental_id: uuid.UUID, overall: int, body: str | None,
                 now: datetime | None = None) -> dict[str, Any]:
    from vendii.modules.reputation.service import _window

    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _rental(conn, rental_id, lock=True)
        side = await _side(conn, ctx, r)
        if r["status"] not in ("returned", "completed"):
            raise Conflict("reviews open once the car is back", code="not_finished")
        me = ctx.actor.require_account()
        subject, role = ((r["host_account_id"], "host") if side == "renter" else (r["renter_account_id"], "guest"))
        window = await _window(conn)
        try:
            async with conn.begin_nested():
                await db.execute(conn, """
                    INSERT INTO reputation.reviews (car_rental_id, reviewer_account_id, subject_account_id, subject_role,
                                                    overall, body, publish_after)
                    VALUES (:r, :me, :s, :role, :o, :b, :pa)""",
                    {"r": rental_id, "me": me, "s": subject, "role": role, "o": overall,
                     "b": (body or "").strip()[:2000] or None, "pa": now + timedelta(days=window)})
        except DBAPIError:
            raise Conflict("you already reviewed this rental", code="already_reviewed") from None
        both = await db.fetch_all(conn, "SELECT id FROM reputation.reviews WHERE car_rental_id = :r AND status = 'pending'",
                                  {"r": rental_id})
        if len(both) >= 2:  # double-blind: both wrote, both publish now
            await _publish_reviews(conn, [b["id"] for b in both])
        return await _out(conn, ctx, await _rental(conn, rental_id))


# --- the owner's fleet view ---------------------------------------------------------------------------------------

async def fleet(ctx: RequestContext, start: datetime, end: datetime) -> dict[str, Any]:
    """Every rental car of the account (that this person handles): each car's bookings and blocks between start and
    end, and the period's revenue and occupancy."""
    me = ctx.actor.require_account()
    start, end = _aware(start), _aware(end)
    if end <= start or end - start > timedelta(days=100):
        raise _bad("pick up to 100 days", "bad_period", "end")
    async with db.read_only() as conn:
        listings = await db.fetch_all(conn, """
            SELECT l.id, l.public_code, l.title, l.status, l.price_amount, l.price_currency, l.price_period,
                   l.account_id, l.managed_by_account_id, coalesce(t.fleet_size, 1) AS fleet, coalesce(t.enabled, true) AS enabled
              FROM listing.listings l LEFT JOIN booking.car_rental_terms t ON t.listing_id = l.id
             WHERE (l.account_id = :me OR l.managed_by_account_id = :me) AND l.sector_key = 'vehicles'
               AND l.transaction_type IN ('rent_short','rent_long') AND l.deleted_at IS NULL
             ORDER BY l.title""", {"me": me})
        cars = []
        for li in listings:
            if not await _can_host(conn, ctx, dict(li)):
                continue
            rows = await db.fetch_all(conn, """
                SELECT r.id, r.code, r.unit, r.status, lower(r.period) AS start, upper(r.period) AS "end", r.total,
                       r.currency, r.payment_method, r.payment_status, r.with_driver, a.display_name AS renter
                  FROM booking.car_rentals r JOIN identity.accounts a ON a.id = r.renter_account_id
                 WHERE r.listing_id = :l AND r.period && tstzrange(:s, :e, '[)')
                   AND r.status IN ('requested','awaiting_payment','confirmed','active','returned','completed','disputed')
                 ORDER BY lower(r.period)""", {"l": li["id"], "s": start, "e": end})
            blocks = await db.fetch_all(conn, """
                SELECT id, unit, lower(period) AS start, upper(period) AS "end", reason FROM booking.car_rental_blocks
                 WHERE listing_id = :l AND period && tstzrange(:s, :e, '[)')""", {"l": li["id"], "s": start, "e": end})
            cars.append({"listing": {k: li[k] for k in ("id", "public_code", "title", "status", "price_amount",
                                                        "price_currency", "price_period", "enabled")},
                         "fleet": int(li["fleet"]), "rentals": [dict(x) for x in rows], "blocks": [dict(b) for b in blocks]})
    return {"start": start, "end": end, "cars": cars, "stats": fleet_stats(cars, start, end)}


def fleet_stats(cars: list[dict[str, Any]], start: datetime, end: datetime) -> dict[str, Any]:
    """Pure: revenue by currency (rentals held, under way or done, pro rata to the period shown) and occupancy:
    booked car-hours over available car-hours."""
    span = (end - start).total_seconds()
    capacity = sum(c["fleet"] for c in cars) * span
    booked = 0.0
    revenue: dict[str, int] = {}
    counts = {"requests": 0, "upcoming": 0, "out_now": 0}
    now = datetime.now(UTC)
    for c in cars:
        for r in c["rentals"]:
            if r["status"] == "requested":
                counts["requests"] += 1
                continue
            s, e = max(r["start"], start), min(r["end"], end)
            if e <= s:
                continue
            share = (e - s).total_seconds()
            booked += share
            whole = (r["end"] - r["start"]).total_seconds() or 1
            revenue[r["currency"]] = revenue.get(r["currency"], 0) + round(int(r["total"]) * share / whole)
            if r["status"] == "active" or (r["status"] == "confirmed" and r["start"] <= now < r["end"]):
                counts["out_now"] += 1
            elif r["status"] in ("confirmed", "awaiting_payment") and r["start"] > now:
                counts["upcoming"] += 1
    return {"revenue": revenue, "occupancy_pct": round(100 * booked / capacity) if capacity else 0,
            "cars": sum(c["fleet"] for c in cars), **counts}


# --- the rental section: search by dates ------------------------------------------------------------------------

class SearchFilters(pydantic.BaseModel):
    """What a renter can narrow the cars down by, besides the place, the times and the kind of vehicle."""
    driver: bool | None = None
    transmission: list[str] = []
    fuel: list[str] = []
    body: list[str] = []
    make: str | None = None
    seats_min: int | None = None
    price_max_eur: int | None = None          # per day, EUR minor units
    instant: bool = False
    free_cancellation: bool = False
    unlimited_km: bool = False
    delivery: bool = False
    one_way: bool = False
    airport: bool = False                    # the owner hands the car over at an airport
    pay: Literal["card", "cash"] | None = None
    bbox: tuple[float, float, float, float] | None = None   # west, south, east, north
    sort: Literal["recommended", "price_asc", "price_desc", "rating", "newest"] = "recommended"


SEARCH_SQL = """
WITH base AS (
  SELECT d.listing_id, d.card, d.published_at, d.promotion_level, d.quality_score,
         l.price_amount, l.price_period, l.price_currency,
         l.price_eur_minor / CASE l.price_period WHEN 'week' THEN 7 WHEN 'month' THEN 30 WHEN 'year' THEN 365
                                                 WHEN 'hour' THEN 1.0 / 24 ELSE 1 END AS daily_eur,
         coalesce(t.fleet_size, 1) AS fleet, t.listing_id IS NOT NULL AS custom,
         (SELECT round(avg(rv.overall)::numeric, 1) FROM reputation.reviews rv
            JOIN booking.car_rentals cr ON cr.id = rv.car_rental_id
           WHERE cr.listing_id = l.id AND rv.subject_role = 'host' AND rv.status = 'published') AS rating,
         (SELECT count(*) FROM reputation.reviews rv JOIN booking.car_rentals cr ON cr.id = rv.car_rental_id
           WHERE cr.listing_id = l.id AND rv.subject_role = 'host' AND rv.status = 'published') AS reviews,
         (SELECT count(*) FROM booking.car_rentals cr
           WHERE cr.listing_id = l.id AND cr.status IN ('completed', 'returned')) AS trips,
         EXISTS (SELECT 1 FROM booking.car_rental_points ap
                  WHERE ap.listing_id = l.id AND ap.kind = 'airport' AND ap.pickup) AS airport
    FROM search.listing_documents d
    JOIN listing.listings l ON l.id = d.listing_id
    LEFT JOIN booking.car_rental_terms t ON t.listing_id = l.id
   WHERE d.status = 'active' AND d.group_lead AND d.country_code = :cc AND d.sector_key = 'vehicles'
     AND d.transaction_type IN ('rent_short','rent_long') AND coalesce(t.enabled, true)
     AND (CAST(:loc AS text) IS NULL OR d.location_path <@ CAST(:loc AS ltree))
     AND (CAST(:cat AS text) IS NULL OR d.category_path <@ CAST(:cat AS ltree))
     AND (CAST(:drv AS boolean) IS NULL OR (CAST(:drv AS boolean) AND coalesce(t.driver_mode, 'none') <> 'none')
          OR (NOT CAST(:drv AS boolean) AND coalesce(t.driver_mode, 'none') <> 'required'))
     AND (cardinality(CAST(:trans AS text[])) = 0 OR d.card #>> '{attributes,transmission}' = ANY(CAST(:trans AS text[])))
     AND (cardinality(CAST(:fuel AS text[])) = 0 OR d.card #>> '{attributes,fuel_type}' = ANY(CAST(:fuel AS text[])))
     AND (cardinality(CAST(:body AS text[])) = 0 OR d.card #>> '{attributes,body_type}' = ANY(CAST(:body AS text[])))
     AND (CAST(:make AS text) IS NULL OR d.card #>> '{attributes,make}' = CAST(:make AS text))
     AND (CAST(:seats AS int) IS NULL OR (CASE WHEN jsonb_typeof(d.card #> '{attributes,seats}') = 'number'
                                               THEN (d.card #>> '{attributes,seats}')::numeric END) >= CAST(:seats AS int))
     AND (NOT CAST(:instant AS boolean) OR coalesce(t.instant_book, false))
     AND (NOT CAST(:flex AS boolean) OR coalesce(t.cancellation, 'moderate') = 'flexible')
     AND (NOT CAST(:unl AS boolean) OR t.km_per_day IS NULL)
     AND (NOT CAST(:deliv AS boolean) OR t.delivery_fee IS NOT NULL)
     AND (NOT CAST(:oneway AS boolean) OR t.one_way_fee IS NOT NULL)
     AND (NOT CAST(:airport AS boolean) OR EXISTS (SELECT 1 FROM booking.car_rental_points ap
                                                   WHERE ap.listing_id = l.id AND ap.kind = 'airport' AND ap.pickup))
     AND (CAST(:pay AS text) IS NULL OR CAST(:pay AS text) = ANY(coalesce(t.payment_methods, ARRAY['cash'])))
     AND (CAST(:w AS float8) IS NULL OR (
            jsonb_typeof(d.card #> '{map,lat}') = 'number'
            AND (d.card #>> '{map,lng}')::float8 BETWEEN CAST(:w AS float8) AND CAST(:e2 AS float8)
            AND (d.card #>> '{map,lat}')::float8 BETWEEN CAST(:s2 AS float8) AND CAST(:n AS float8)))
     AND coalesce(t.min_days, 1) <= :days AND (t.max_days IS NULL OR t.max_days >= :days)
     AND CAST(:s AS timestamptz) >= CAST(:now AS timestamptz) + make_interval(hours => coalesce(t.notice_hours, 12))
     AND CAST(:s AS timestamptz) <= CAST(:now AS timestamptz) + make_interval(days => coalesce(t.horizon_days, 365))
     AND NOT EXISTS (SELECT 1 FROM booking.car_rental_blocks b
                      WHERE b.listing_id = l.id AND b.unit IS NULL AND b.period && tstzrange(:s, :e, '[)'))
     AND (SELECT count(DISTINCT u) FROM (
            SELECT r.unit AS u FROM booking.car_rentals r
             WHERE r.listing_id = l.id AND r.status IN ('awaiting_payment','confirmed','active')
               AND r.period && tstzrange(:s, :e, '[)')
            UNION ALL
            SELECT b.unit FROM booking.car_rental_blocks b
             WHERE b.listing_id = l.id AND b.unit IS NOT NULL AND b.period && tstzrange(:s, :e, '[)')) x)
         < coalesce(t.fleet_size, 1)
), priced AS (
  SELECT *, min(daily_eur) OVER () AS min_eur, max(daily_eur) OVER () AS max_eur FROM base
)
SELECT *, count(*) OVER () AS total
  FROM priced
 WHERE (CAST(:pmax AS bigint) IS NULL OR daily_eur <= CAST(:pmax AS bigint))
 ORDER BY __ORDER__
 LIMIT :lim OFFSET :off"""

SEARCH_ORDER = {
    "recommended": "promotion_level DESC NULLS LAST, rating DESC NULLS LAST, quality_score DESC NULLS LAST, "
                   "daily_eur ASC NULLS LAST, listing_id",
    "price_asc": "daily_eur ASC NULLS LAST, listing_id",
    "price_desc": "daily_eur DESC NULLS LAST, listing_id",
    "rating": "rating DESC NULLS LAST, reviews DESC, daily_eur ASC NULLS LAST, listing_id",
    "newest": "published_at DESC NULLS LAST, listing_id",
}


async def search(settings: Settings, ctx: RequestContext, *, start: datetime, end: datetime, location: str | None,
                 category: str | None, driver: bool | None = None, filters: SearchFilters | None = None,
                 limit: int = 24, offset: int = 0, now: datetime | None = None) -> dict[str, Any]:
    """Cars for rent with at least one car free for the whole time asked, priced for those dates.

    Its own search, apart from the general one: it knows the rental times, the owner's terms (driver, payment,
    cancellation, km, delivery, one-way) and the cars already out, and it sorts by the price of the trip."""
    from vendii.modules.search.router import _card

    now = now or datetime.now(UTC)
    start, end = _aware(start), _aware(end)
    f = filters or SearchFilters()
    if driver is not None and f.driver is None:
        f = f.model_copy(update={"driver": driver})
    if end <= start:
        raise _bad("the return is before the pick-up", "bad_period", "end")
    if end - start > timedelta(days=366):
        raise _bad("a rental lasts a year at most", "too_long", "end")
    days = pricing.rental_days(start, end)
    w, s2, e2, n = f.bbox if f.bbox else (None, None, None, None)
    sql = SEARCH_SQL.replace("__ORDER__", SEARCH_ORDER[f.sort])
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, sql, {
            "cc": ctx.country, "loc": location, "cat": category, "drv": f.driver, "trans": f.transmission,
            "fuel": f.fuel, "body": f.body, "make": f.make, "seats": f.seats_min, "instant": f.instant,
            "flex": f.free_cancellation, "unl": f.unlimited_km, "deliv": f.delivery, "oneway": f.one_way,
            "airport": f.airport, "pay": f.pay, "w": w, "s2": s2, "e2": e2, "n": n, "pmax": f.price_max_eur, "days": days,
            "s": start, "e": end, "now": now, "lim": limit + 1, "off": offset})
        items = []
        for r in rows[:limit]:
            terms = await _terms(conn, r["listing_id"]) if r["custom"] else dict(DEFAULT_TERMS)
            daily = pricing.daily_rate(r["price_amount"], r["price_period"])
            with_driver = terms["driver_mode"] == "required" or (bool(f.driver) and terms["driver_mode"] != "none")
            q = pricing.quote(daily=daily or 0, days=days, terms=terms, with_driver=with_driver) \
                if daily is not None else None
            items.append({**_card(settings, r), "id": r["listing_id"],
                          "rental": {"days": days, "total": q.total if q else None, "daily": daily,
                                     "currency": r["price_currency"], "instant": bool(terms["instant_book"]),
                                     "driver_mode": terms["driver_mode"], "with_driver": with_driver,
                                     "payment_methods": terms["payment_methods"], "fleet": int(r["fleet"]),
                                     "cancellation": terms["cancellation"], "km_per_day": terms["km_per_day"],
                                     "deposit": terms["deposit_amount"], "delivery": terms["delivery_fee"] is not None,
                                     "one_way": terms["one_way_fee"] is not None, "airport": bool(r["airport"]),
                                     "min_driver_age": terms["min_driver_age"],
                                     "rating": float(r["rating"]) if r["rating"] is not None else None,
                                     "reviews": int(r["reviews"]), "trips": int(r["trips"])}})
    first = rows[0] if rows else None
    return {"items": items, "has_more": len(rows) > limit, "days": days,
            "total": int(first["total"]) if first else 0,
            "price_range_eur": ({"min": int(first["min_eur"]), "max": int(first["max_eur"])}
                                if first and first["min_eur"] is not None else None)}


# --- the clock ------------------------------------------------------------------------------------------------------

async def tick(conn: AsyncConnection, now: datetime | None = None) -> int:
    """Lapse unanswered requests and unpaid holds, remind both sides before pick-up and return, tell them when a car
    is late, close rentals whose problem window passed (their payout falls due), close rentals nobody recorded, and
    refresh the "rented" mark on cards when a rental starts or ends."""
    from vendii.modules.listing.service import show_in_search

    now = now or datetime.now(UTC)
    n = 0
    lapsed = await db.fetch_all(conn, """
        UPDATE booking.car_rentals SET status = 'expired', respond_by = NULL,
               closed_reason = CASE WHEN respond_by <= :now THEN 'no_answer' ELSE 'pickup_passed' END
         WHERE status = 'requested' AND (respond_by <= :now OR lower(period) <= :now) RETURNING id""", {"now": now})
    unpaid = await db.fetch_all(conn, """
        UPDATE booking.car_rentals SET status = 'expired', closed_reason = 'not_paid', payment_by = NULL
         WHERE status = 'awaiting_payment' AND payment_by <= :now RETURNING id, listing_id""", {"now": now})
    for row in [*lapsed, *unpaid]:
        r = await _rental(conn, row["id"])
        await _notify(conn, [r["renter_account_id"]], "car_rental_expired", r)
        await _ledger(conn, row["id"], now)
    for row in unpaid:
        await show_in_search(conn, row["listing_id"])
    n += len(lapsed) + len(unpaid)

    due = await db.fetch_all(conn, """
        UPDATE booking.car_rentals SET reminder_pickup_at = :now
         WHERE status = 'confirmed' AND reminder_pickup_at IS NULL AND lower(period) > :now
           AND lower(period) <= CAST(:now AS timestamptz) + interval '24 hours' RETURNING id""", {"now": now})
    for row in due:
        r = await _rental(conn, row["id"])
        await _notify(conn, [r["renter_account_id"], r["listing_account_id"]], "car_rental_pickup_reminder", r,
                      email=True)
    back = await db.fetch_all(conn, """
        UPDATE booking.car_rentals SET reminder_return_at = :now
         WHERE status = 'active' AND reminder_return_at IS NULL AND upper(period) > :now
           AND upper(period) <= CAST(:now AS timestamptz) + interval '24 hours' RETURNING id""", {"now": now})
    for row in back:
        r = await _rental(conn, row["id"])
        await _notify(conn, [r["renter_account_id"]], "car_rental_return_reminder", r)
    late = await db.fetch_all(conn, """
        UPDATE booking.car_rentals SET overdue_notified_at = :now
         WHERE status = 'active' AND overdue_notified_at IS NULL AND upper(period) + interval '1 hour' <= :now
        RETURNING id""", {"now": now})
    for row in late:
        r = await _rental(conn, row["id"])
        await _notify(conn, [r["renter_account_id"], r["listing_account_id"]], "car_rental_overdue", r, email=True)
    n += len(due) + len(back) + len(late)

    done = await db.fetch_all(conn, """
        UPDATE booking.car_rentals SET status = 'completed',
               payout_status = CASE WHEN payment_status = 'paid' THEN 'due' ELSE payout_status END
         WHERE status = 'returned' AND dispute_until <= :now RETURNING id""", {"now": now})
    # Nobody recorded a pick-up and the rental time is long over: close it so it stops showing as upcoming.
    stale = await db.fetch_all(conn, """
        UPDATE booking.car_rentals SET status = 'completed', closed_reason = 'not_recorded',
               payout_status = CASE WHEN payment_status = 'paid' THEN 'due' ELSE payout_status END
         WHERE status = 'confirmed' AND upper(period) + interval '1 day' <= :now RETURNING id""", {"now": now})
    n += len(done) + len(stale)
    for row in [*done, *stale]:   # the payout (card) or the fee owed (cash) falls due
        await _ledger(conn, row["id"], now)

    # Reviews whose window closed publish even if the other side never wrote one.
    ripe = await db.fetch_all(conn, """
        SELECT id FROM reputation.reviews WHERE car_rental_id IS NOT NULL AND status = 'pending' AND publish_after <= :now""",
        {"now": now})
    if ripe:
        n += await _publish_reviews(conn, [r["id"] for r in ripe])

    # Cards show "rented until …" while every car of a listing is out: refresh them as rentals start and end.
    flips = await db.fetch_all(conn, """
        SELECT DISTINCT listing_id FROM booking.car_rentals
         WHERE status IN ('confirmed','active','returned','completed')
           AND ((lower(period) > :since AND lower(period) <= :now) OR (upper(period) > :since AND upper(period) <= :now))""",
        {"since": now - timedelta(minutes=10), "now": now})
    for row in flips:
        await show_in_search(conn, row["listing_id"])
    return n
