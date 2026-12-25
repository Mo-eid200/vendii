"""Stays: a booking platform for hotels, hostels, apartments and every place to stay by the night.

A listing for daily rent (a home, villa or room, or a place in "Hotels and stays") is a property. Its owner sets:
  * what kind of place it is, its stars, check-in and check-out times, its facilities and languages;
  * instant booking or booking on request, card (on VENDII) or pay at the property, or both;
  * the cancellation policy (flexible, moderate, strict), discounts for a week or a month, a cleaning fee, the
    city tax (paid at the property), the damage deposit and the house rules (children, pets, smoking, parties).

A property has room types: a number of identical rooms, beds or whole places, each with its guests, beds, size,
nightly price (and a weekend price), fees for extra guests and children, minimum and maximum stay, breakfast
(included, optional at a price, or none) and, if the owner wants it, a cheaper non-refundable rate. Seasonal
prices, longer minimum stays and closed dates are set per date range; rooms can be taken out of sale.

A guest books a number of rooms of one room type for a set of nights. Free rooms are counted per night, and the
room type is locked while a booking is made, so two guests can never take the last room at once. Card payments
run in test mode until a payment provider is set up; the money of every reservation goes to the shared payments
ledger (what the property gets or owes, and when). After the stay both sides review each other.

Dates are the property's own: a stay of 10 to 12 March is two nights there, whatever the guest's time zone. Times
(when a request lapses, when cancelling stops being free) are worked out at the property's check-in time, in the
time zone of the listing's country.
"""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

import pydantic
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed
from vendii.core.outbox import audit
from vendii.core.platform_settings import setting_int
from vendii.modules.stays import pricing
from vendii.modules.stays.pricing import Rate, StayError

HELD = ("awaiting_payment", "confirmed", "checked_in")
OPEN = ("requested", "awaiting_payment", "confirmed")
LIVE_LISTING = ("active", "reserved", "under_offer")
CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
MAX_ROOM_TYPES = 50
MAX_ROOM_PHOTOS = 12
MAX_NIGHTS = 90

PROPERTY_TYPES = ("hotel", "hostel", "apartment", "aparthotel", "guesthouse", "bnb", "villa", "resort", "motel",
                  "holiday_home", "room", "camping", "other")
ROOM_KINDS = ("room", "suite", "private_room", "dorm_bed", "studio", "apartment", "entire_place", "villa")
BED_TYPES = ("single", "double", "queen", "king", "twin", "sofa_bed", "bunk", "futon", "crib")
AMENITIES = frozenset({
    "wifi", "air_conditioning", "heating", "kitchen", "washer", "dryer", "parking", "free_parking", "pool", "gym",
    "spa", "sauna", "restaurant", "bar", "room_service", "front_desk_24h", "airport_shuttle", "elevator",
    "beach_access", "beachfront", "sea_view", "mountain_view", "balcony", "terrace", "garden", "bbq", "family_rooms",
    "non_smoking_rooms", "wheelchair_access", "ev_charging", "pets_allowed", "workspace", "tv", "laundry",
    "luggage_storage", "kids_club", "playground", "breakfast_available", "self_check_in", "security_24h",
})
ROOM_AMENITIES = frozenset({
    "private_bathroom", "shared_bathroom", "kitchenette", "kitchen", "tv", "minibar", "safe", "kettle",
    "coffee_machine", "desk", "balcony", "terrace", "sea_view", "city_view", "garden_view", "air_conditioning",
    "heating", "bathtub", "shower", "hairdryer", "washer", "soundproofing", "iron", "wifi", "towels", "linens",
    "lockers", "private_entrance", "pool_view",
})
REVIEW_SCORES = ("cleanliness", "comfort", "location", "facilities", "staff", "value")
LANG_RE = re.compile(r"^[a-z]{2}$")

# What kind of place a listing is when its owner hasn't said, from its category.
TYPE_BY_CATEGORY = {
    "real_estate.hospitality": "hotel", "real_estate.residential.apartments": "apartment",
    "real_estate.residential.studios": "apartment", "real_estate.residential.condos": "apartment",
    "real_estate.residential.houses": "holiday_home", "real_estate.residential.villas": "villa",
    "real_estate.residential.rooms": "room",
}

Role = Literal["guest", "host"]

DEFAULT_PROPERTY: dict[str, Any] = {
    "enabled": True, "property_type": "apartment", "stars": None, "check_in_from": time(14, 0), "check_in_until": None,
    "check_out_until": time(11, 0), "instant_book": True, "respond_hours": 24, "payment_methods": ["card"],
    "cancellation": "moderate", "notice_days": 0, "horizon_days": 365, "weekly_discount_pct": 0,
    "monthly_discount_pct": 0, "cleaning_fee": None, "city_tax": None, "city_tax_basis": "person_night",
    "deposit_amount": None, "children_allowed": True, "min_checkin_age": 18, "pets": "no", "pet_fee": None,
    "smoking": False, "parties": False, "quiet_from": None, "quiet_until": None, "amenities": [], "languages": [],
    "rules": None,
}

LISTING_SQL = """
SELECT l.id, l.public_code, l.title, l.account_id, l.managed_by_account_id, l.status, l.sector_key,
       l.transaction_type, l.price_amount, l.price_currency, l.price_period, l.country_code, l.deleted_at,
       l.attributes, cat.path::text AS category_path, coalesce(co.timezone, 'UTC') AS timezone
  FROM listing.listings l
  JOIN catalog.categories cat ON cat.id = l.category_id
  LEFT JOIN geo.countries co ON co.code = l.country_code
 WHERE l.id = :id
"""

RES_SQL = """
SELECT r.*, lower(r.stay) AS check_in, upper(r.stay) AS check_out,
       l.public_code, l.title, l.account_id AS listing_account_id, l.managed_by_account_id, l.country_code,
       coalesce(co.timezone, 'UTC') AS timezone,
       rt.name AS room_name, rt.kind AS room_kind,
       coalesce(p.check_in_from, time '14:00') AS check_in_from, p.check_in_until,
       coalesce(p.check_out_until, time '11:00') AS check_out_until,
       coalesce(p.cancellation, 'moderate') AS cancellation, coalesce(p.property_type, 'apartment') AS property_type,
       ga.display_name AS guest_account_name, ga.handle AS guest_handle,
       ha.display_name AS host_name, ha.handle AS host_handle,
       (SELECT v.storage_key FROM listing.listing_media lm
          JOIN media.variants v ON v.asset_id = lm.asset_id AND v.variant = 'card_640'
         WHERE lm.listing_id = l.id ORDER BY lm.is_cover DESC, lm.position LIMIT 1) AS cover_key
  FROM booking.stay_reservations r
  JOIN listing.listings l ON l.id = r.listing_id
  JOIN booking.stay_room_types rt ON rt.id = r.room_type_id
  LEFT JOIN booking.stay_properties p ON p.listing_id = r.listing_id
  LEFT JOIN geo.countries co ON co.code = l.country_code
  JOIN identity.accounts ga ON ga.id = r.guest_account_id
  JOIN identity.accounts ha ON ha.id = r.host_account_id
"""


# --- request bodies ---------------------------------------------------------------------------------------------

def _bad(msg: str, code: str, field: str | None = None) -> ValidationFailed:
    details = {"fields": [{"field": field, "code": code}]} if field else None
    return ValidationFailed(msg, code=code, details=details)


class PropertyIn(pydantic.BaseModel):
    enabled: bool = True
    property_type: Literal[PROPERTY_TYPES] = "apartment"  # type: ignore[valid-type]
    stars: int | None = pydantic.Field(default=None, ge=1, le=5)
    check_in_from: time = time(14, 0)
    check_in_until: time | None = None
    check_out_until: time = time(11, 0)
    instant_book: bool = True
    respond_hours: int = pydantic.Field(default=24, ge=1, le=72)
    payment_methods: list[Literal["card", "cash"]] = pydantic.Field(default=["card"], min_length=1)
    cancellation: Literal["flexible", "moderate", "strict"] = "moderate"
    notice_days: int = pydantic.Field(default=0, ge=0, le=60)
    horizon_days: int = pydantic.Field(default=365, ge=30, le=730)
    weekly_discount_pct: int = pydantic.Field(default=0, ge=0, le=90)
    monthly_discount_pct: int = pydantic.Field(default=0, ge=0, le=90)
    cleaning_fee: int | None = pydantic.Field(default=None, ge=0, le=100_000_000)
    city_tax: int | None = pydantic.Field(default=None, ge=0, le=10_000_000)
    city_tax_basis: Literal["person_night", "room_night", "stay"] = "person_night"
    deposit_amount: int | None = pydantic.Field(default=None, ge=0, le=10_000_000_000)
    children_allowed: bool = True
    min_checkin_age: int = pydantic.Field(default=18, ge=16, le=30)
    pets: Literal["no", "yes", "on_request"] = "no"
    pet_fee: int | None = pydantic.Field(default=None, ge=0, le=100_000_000)
    smoking: bool = False
    parties: bool = False
    quiet_from: time | None = None
    quiet_until: time | None = None
    amenities: list[str] = pydantic.Field(default_factory=list, max_length=60)
    languages: list[str] = pydantic.Field(default_factory=list, max_length=20)
    rules: str | None = pydantic.Field(default=None, max_length=2000)

    @pydantic.field_validator("payment_methods")
    @classmethod
    def _methods(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))

    @pydantic.field_validator("amenities")
    @classmethod
    def _amenities(cls, v: list[str]) -> list[str]:
        bad = [a for a in v if a not in AMENITIES]
        if bad:
            raise ValueError(f"unknown facilities: {', '.join(bad[:5])}")
        return sorted(set(v))

    @pydantic.field_validator("languages")
    @classmethod
    def _languages(cls, v: list[str]) -> list[str]:
        out = [x.strip().lower() for x in v]
        if any(not LANG_RE.match(x) for x in out):
            raise ValueError("languages are two-letter codes such as en or sq")
        return sorted(set(out))

    @pydantic.model_validator(mode="after")
    def _check(self) -> PropertyIn:
        if self.check_in_until is not None and self.check_in_until == self.check_in_from:
            raise ValueError("check-in can't end when it starts")
        if self.stars is not None and self.property_type not in ("hotel", "aparthotel", "resort", "motel", "guesthouse", "bnb"):
            self.stars = None
        if (self.quiet_from is None) != (self.quiet_until is None):
            raise ValueError("give both ends of the quiet hours, or neither")
        return self


class BedIn(pydantic.BaseModel):
    type: Literal[BED_TYPES]  # type: ignore[valid-type]
    count: int = pydantic.Field(default=1, ge=1, le=20)


class RoomIn(pydantic.BaseModel):
    name: str = pydantic.Field(min_length=1, max_length=120)
    kind: Literal[ROOM_KINDS] = "room"  # type: ignore[valid-type]
    inventory: int = pydantic.Field(default=1, ge=1, le=1000)
    max_adults: int = pydantic.Field(default=2, ge=1, le=30)
    max_children: int = pydantic.Field(default=0, ge=0, le=20)
    included_guests: int | None = pydantic.Field(default=None, ge=1, le=30)
    beds: list[BedIn] = pydantic.Field(default_factory=list, max_length=10)
    size_m2: int | None = pydantic.Field(default=None, ge=1, le=10000)
    base_price: int = pydantic.Field(ge=0, le=100_000_000)
    weekend_price: int | None = pydantic.Field(default=None, ge=0, le=100_000_000)
    extra_guest_fee: int | None = pydantic.Field(default=None, ge=0, le=10_000_000)
    child_fee: int | None = pydantic.Field(default=None, ge=0, le=10_000_000)
    min_nights: int = pydantic.Field(default=1, ge=1, le=365)
    max_nights: int | None = pydantic.Field(default=None, ge=1, le=365)
    nonref_discount_pct: int | None = pydantic.Field(default=None, ge=1, le=90)
    breakfast: Literal["none", "included", "optional"] = "none"
    breakfast_price: int | None = pydantic.Field(default=None, ge=0, le=10_000_000)
    amenities: list[str] = pydantic.Field(default_factory=list, max_length=40)
    photo_ids: list[uuid.UUID] = pydantic.Field(default_factory=list, max_length=MAX_ROOM_PHOTOS)
    description: str | None = pydantic.Field(default=None, max_length=2000)
    active: bool = True
    sort_order: int = pydantic.Field(default=0, ge=-1000, le=1000)

    @pydantic.field_validator("name", "description")
    @classmethod
    def _strip(cls, v: str | None) -> str | None:
        return v.strip() or None if v is not None else None

    @pydantic.field_validator("amenities")
    @classmethod
    def _amenities(cls, v: list[str]) -> list[str]:
        bad = [a for a in v if a not in ROOM_AMENITIES]
        if bad:
            raise ValueError(f"unknown room facilities: {', '.join(bad[:5])}")
        return sorted(set(v))

    @pydantic.model_validator(mode="after")
    def _check(self) -> RoomIn:
        if not self.name:
            raise ValueError("give the room a name")
        if self.included_guests is None:
            self.included_guests = self.max_adults
        if self.included_guests > self.max_adults:
            raise ValueError("the price can't include more guests than the room takes")
        if self.max_nights is not None and self.max_nights < self.min_nights:
            raise ValueError("the longest stay is shorter than the shortest")
        if self.breakfast == "optional" and self.breakfast_price is None:
            raise ValueError("give the breakfast price")
        if self.breakfast != "optional":
            self.breakfast_price = None
        if self.kind == "dorm_bed":       # a bed in a dorm: one guest per bed
            self.max_adults, self.included_guests, self.max_children = 1, 1, 0
        return self


class RateIn(pydantic.BaseModel):
    room_type_id: uuid.UUID
    start: date
    end: date                                    # the night before this day is the last one
    price: int | None = pydantic.Field(default=None, ge=0, le=100_000_000)
    min_nights: int | None = pydantic.Field(default=None, ge=1, le=365)
    closed: bool = False
    closed_to_arrival: bool = False

    @pydantic.model_validator(mode="after")
    def _check(self) -> RateIn:
        if self.end <= self.start:
            raise ValueError("the end comes before the start")
        if (self.end - self.start).days > 731:
            raise ValueError("set at most two years at once")
        return self


class BlockIn(pydantic.BaseModel):
    room_type_id: uuid.UUID
    start: date
    end: date
    rooms: int = pydantic.Field(default=1, ge=1, le=1000)
    reason: str | None = pydantic.Field(default=None, max_length=200)


class StayIn(pydantic.BaseModel):
    room_type_id: uuid.UUID
    check_in: date
    check_out: date
    adults: int = pydantic.Field(default=2, ge=1, le=300)
    children: int = pydantic.Field(default=0, ge=0, le=200)
    rooms: int = pydantic.Field(default=1, ge=1, le=50)
    rate_plan: Literal["standard", "non_refundable"] = "standard"
    breakfast: bool = False


class BookIn(StayIn):
    payment_method: Literal["card", "cash"] = "card"
    guest_name: str | None = pydantic.Field(default=None, max_length=120)
    arrival_time: time | None = None
    special_requests: str | None = pydantic.Field(default=None, max_length=1000)


class ReviewIn(pydantic.BaseModel):
    overall: int = pydantic.Field(ge=1, le=5)
    scores: dict[str, int] = pydantic.Field(default_factory=dict)
    body: str | None = pydantic.Field(default=None, max_length=2000)

    @pydantic.field_validator("scores")
    @classmethod
    def _scores(cls, v: dict[str, int]) -> dict[str, int]:
        out = {}
        for k, n in v.items():
            if k not in REVIEW_SCORES or not isinstance(n, int) or not 1 <= n <= 5:
                raise ValueError(f"scores are 1 to 5 for: {', '.join(REVIEW_SCORES)}")
            out[k] = n
        return out


# --- helpers --------------------------------------------------------------------------------------------------------

def _code() -> str:
    return "ST-" + "".join(secrets.choice(CODE_ALPHABET) for _ in range(7))


def _stayable(listing: dict[str, Any]) -> bool:
    return bool(listing["sector_key"] == "real_estate" and listing["transaction_type"] == "rent_short")


def _hosts(listing: dict[str, Any]) -> list[uuid.UUID]:
    out = [listing["account_id"]]
    mgr = listing.get("managed_by_account_id")
    if mgr and mgr not in out:
        out.append(mgr)
    return out


def _d(v: Any) -> date:
    """A date column as a date (drivers may hand back text)."""
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def _t(v: Any) -> time | None:
    """A time column as a time (drivers may hand back text)."""
    if v is None or isinstance(v, time):
        return v
    return time.fromisoformat(str(v)[:8])


def _hhmm(v: Any) -> str | None:
    t = _t(v)
    return t.strftime("%H:%M") if t is not None else None


TIME_KEYS = ("check_in_from", "check_in_until", "check_out_until", "quiet_from", "quiet_until")


def _tz(name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(name or "UTC")
    except (KeyError, ValueError):
        return ZoneInfo("UTC")


def _at(day: date, at: time, tz: str | None) -> datetime:
    """A local date and time at the property, as an instant."""
    return datetime.combine(day, at, tzinfo=_tz(tz)).astimezone(UTC)


def _today(now: datetime, tz: str | None) -> date:
    return now.astimezone(_tz(tz)).date()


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
    if not _stayable(listing):
        raise _bad("only places for daily rent take Stays bookings", "not_for_stays")
    return listing


def _default_type(listing: dict[str, Any]) -> str:
    path = listing.get("category_path") or ""
    for prefix, kind in TYPE_BY_CATEGORY.items():
        if path == prefix or path.startswith(prefix + "."):
            return kind
    return "apartment"


async def _property(conn: AsyncConnection, listing: dict[str, Any]) -> dict[str, Any]:
    row = await db.fetch_one(conn, "SELECT * FROM booking.stay_properties WHERE listing_id = :l", {"l": listing["id"]})
    if row is None:
        out = dict(DEFAULT_PROPERTY)
        out["property_type"] = _default_type(listing)
        attrs = listing.get("attributes") or {}
        if isinstance(attrs.get("amenities"), list):    # a home's own facilities carry over
            out["amenities"] = sorted({a for a in attrs["amenities"] if a in AMENITIES})
        out["custom"] = False
        return out
    out = {k: row[k] for k in DEFAULT_PROPERTY}
    for k in TIME_KEYS:
        out[k] = _t(out[k])
    out["payment_methods"] = list(row["payment_methods"] or ["card"])
    out["amenities"] = list(row["amenities"] or [])
    out["languages"] = list(row["languages"] or [])
    out["custom"] = True
    return out


def _room_out(r: dict[str, Any], *, settings: Settings | None = None) -> dict[str, Any]:
    out = {k: r[k] for k in ("id", "name", "kind", "inventory", "max_adults", "max_children", "included_guests",
                             "size_m2", "base_price", "weekend_price", "extra_guest_fee", "child_fee", "min_nights",
                             "max_nights", "nonref_discount_pct", "breakfast", "breakfast_price", "description",
                             "active", "sort_order")}
    out["beds"] = list(r["beds"] or [])
    out["amenities"] = list(r["amenities"] or [])
    out["photo_ids"] = [str(x) for x in (r["photo_ids"] or [])]
    out["ical_token"] = r.get("ical_token")
    return out


async def _rooms(conn: AsyncConnection, listing_id: uuid.UUID, *, active_only: bool = False,
                 lock: bool = False) -> list[dict[str, Any]]:
    rows = await db.fetch_all(conn, f"""
        SELECT * FROM booking.stay_room_types WHERE listing_id = :l {"AND active" if active_only else ""}
         ORDER BY sort_order, created_at {"FOR UPDATE" if lock else ""}""", {"l": listing_id})
    return [dict(r) for r in rows]


async def _rates(conn: AsyncConnection, room_ids: list[uuid.UUID], start: date, end: date) -> dict[uuid.UUID, dict[date, Rate]]:
    out: dict[uuid.UUID, dict[date, Rate]] = {rid: {} for rid in room_ids}
    if not room_ids:
        return out
    rows = await db.fetch_all(conn, """
        SELECT room_type_id, lower(days) AS s, upper(days) AS e, price, min_nights, closed, closed_to_arrival
          FROM booking.stay_rates
         WHERE room_type_id = ANY(:ids) AND days && daterange(CAST(:s AS date), CAST(:e AS date), '[)')""",
        {"ids": room_ids, "s": start, "e": end})
    for r in rows:
        rate = Rate(price=r["price"], min_nights=r["min_nights"], closed=bool(r["closed"]),
                    closed_to_arrival=bool(r["closed_to_arrival"]))
        d = max(_d(r["s"]), start)
        while d < min(_d(r["e"]), end):
            out[r["room_type_id"]][d] = rate
            d += timedelta(days=1)
    return out


async def _held(conn: AsyncConnection, room_ids: list[uuid.UUID], start: date, end: date, *,
                exclude: uuid.UUID | None = None) -> dict[uuid.UUID, list[tuple[date, date, int]]]:
    """Rooms of each type held between start and end: by reservations that hold rooms, and by blocks."""
    out: dict[uuid.UUID, list[tuple[date, date, int]]] = {rid: [] for rid in room_ids}
    if not room_ids:
        return out
    rows = await db.fetch_all(conn, """
        SELECT room_type_id, lower(stay) AS s, upper(stay) AS e, rooms FROM booking.stay_reservations
         WHERE room_type_id = ANY(:ids) AND status IN ('awaiting_payment', 'confirmed', 'checked_in')
           AND stay && daterange(CAST(:s AS date), CAST(:e AS date), '[)') AND (CAST(:x AS uuid) IS NULL OR id <> :x)
        UNION ALL
        SELECT room_type_id, lower(days), upper(days), rooms FROM booking.stay_blocks
         WHERE room_type_id = ANY(:ids) AND days && daterange(CAST(:s AS date), CAST(:e AS date), '[)')""",
        {"ids": room_ids, "s": start, "e": end, "x": exclude})
    for r in rows:
        out[r["room_type_id"]].append((_d(r["s"]), _d(r["e"]), int(r["rooms"])))
    return out


def _free(room: dict[str, Any], nights: list[date], held: list[tuple[date, date, int]]) -> int:
    per = pricing.free_rooms(int(room["inventory"]), nights, held)
    return min(per.values()) if per else 0


def _check_window(prop: dict[str, Any], listing: dict[str, Any], check_in: date, check_out: date,
                  now: datetime) -> None:
    today = _today(now, listing["timezone"])
    if check_out <= check_in:
        raise _bad("check-out comes after check-in", "bad_dates", "check_out")
    if (check_out - check_in).days > MAX_NIGHTS:
        raise _bad(f"a stay lasts {MAX_NIGHTS} nights at most here", "too_long", "check_out")
    if check_in < today + timedelta(days=int(prop["notice_days"])):
        raise _bad("these dates are too soon for this place", "too_soon", "check_in")
    if check_in > today + timedelta(days=int(prop["horizon_days"])):
        raise _bad("this place doesn't take bookings that far ahead yet", "too_far", "check_in")


def _stay_error(e: StayError) -> ValidationFailed:
    messages = {
        "bad_dates": "check-out comes after check-in", "bad_guests": "check the number of guests",
        "adult_per_room": "each room needs at least one adult", "no_children": "this place doesn't take children",
        "too_many_adults": "too many adults for this room", "too_many_children": "too many children for this room",
        "min_nights": "the stay is shorter than this room's minimum", "max_nights": "the stay is longer than this room allows",
        "closed_to_arrival": "guests can't arrive on that day", "closed": "this room isn't sold on some of those nights",
        "no_nonrefundable": "this room has no non-refundable rate", "no_breakfast": "breakfast isn't offered for this room",
        "bad_rate_plan": "unknown rate",
    }
    details: dict[str, Any] = {"fields": [{"field": "room_type_id", "code": e.code}]}
    if e.value is not None:
        details["limit"] = e.value
    return ValidationFailed(messages.get(e.code, e.code), code=e.code, details=details)


async def _card_open(settings: Settings, ctx: RequestContext) -> bool:
    from vendii.core.platform_settings import test_payments_allowed

    return bool(await test_payments_allowed(settings.is_prod, ctx.actor))


async def _fee_pct(conn: AsyncConnection) -> int:
    return await setting_int(conn, "stays.platform_fee_pct", 12, lo=0, hi=50)


def _quote(room: dict[str, Any], prop: dict[str, Any], listing: dict[str, Any], body: StayIn,
           rates: dict[date, Rate]) -> pricing.StayQuote:
    try:
        return pricing.quote(room=room, prop=prop, check_in=body.check_in, check_out=body.check_out, adults=body.adults,
                             children=body.children, rooms=body.rooms, rate_plan=body.rate_plan,
                             breakfast=body.breakfast, rates=rates,
                             check_in_at=_at(body.check_in, prop["check_in_from"], listing["timezone"]))
    except StayError as e:
        raise _stay_error(e) from None


# --- notifications ----------------------------------------------------------------------------------------------

async def _notify(conn: AsyncConnection, accounts: list[uuid.UUID], kind: str, res: dict[str, Any], *,
                  email: bool = False) -> None:
    from vendii.config import get_settings
    from vendii.core.logging import log
    from vendii.modules.notify.service import email_account, notify

    params = {"title": res["title"], "code": res["code"], "room": res["room_name"], "rooms": res["rooms"],
              "dates": f"{res['check_in'].isoformat()} – {res['check_out'].isoformat()}", "nights": res["nights"]}
    link = f"/account/stays?id={res['id']}"
    for acc in dict.fromkeys(accounts):
        await notify(conn, account_id=acc, kind=kind, title_key=f"notify.{kind}", params=params, link=link)
        if not email:
            continue
        try:  # best effort: a mail that can't go out never undoes the change
            async with conn.begin_nested():
                await email_account(conn, get_settings(), acc, kind, params, link)
        except Exception as exc:
            log.warning("stay_email_failed", template=kind, error=str(exc)[:200])


async def _ledger(conn: AsyncConnection, res_id: uuid.UUID, now: datetime | None = None) -> None:
    """Keep the reservation's row in the payments ledger in step (what the property gets or owes, and when)."""
    from vendii.config import get_settings
    from vendii.modules.payouts.service import sync_stay

    await sync_stay(conn, get_settings(), res_id, now)


# --- the owner sets the place up --------------------------------------------------------------------------------

def _prop_out(prop: dict[str, Any]) -> dict[str, Any]:
    out = {k: prop[k] for k in DEFAULT_PROPERTY}
    for k in TIME_KEYS:
        out[k] = _hhmm(prop[k])
    out["custom"] = prop.get("custom", True)
    return out


async def get_setup(ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any]:
    """The property's settings and its room types, for its owner's side."""
    async with db.read_only() as conn:
        listing = await _host_listing(conn, ctx, listing_id)
        prop = await _property(conn, listing)
        rooms = await _rooms(conn, listing_id)
        return {"listing_id": listing_id, "currency": listing["price_currency"], "timezone": listing["timezone"],
                "property": _prop_out(prop), "rooms": [_room_out(r) for r in rooms],
                "amenities": sorted(AMENITIES), "room_amenities": sorted(ROOM_AMENITIES)}


async def put_property(ctx: RequestContext, listing_id: uuid.UUID, body: PropertyIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        await _host_listing(conn, ctx, listing_id, lock=True)
        values = body.model_dump()
        cols = list(values)
        await db.execute(conn, f"""
            INSERT INTO booking.stay_properties (listing_id, {", ".join(cols)})
            VALUES (:listing_id, {", ".join(":" + c for c in cols)})
            ON CONFLICT (listing_id) DO UPDATE SET {", ".join(f"{c} = EXCLUDED.{c}" for c in cols)}""",
            {"listing_id": listing_id, **values})
        await audit(conn, ctx, action="stay.property", target_type="listing", target_id=listing_id,
                    after={"type": body.property_type, "instant": body.instant_book, "pay": body.payment_methods,
                           "cancellation": body.cancellation})
        from vendii.modules.listing.service import show_in_search

        await show_in_search(conn, listing_id)
    return await get_setup(ctx, listing_id)


async def _check_photos(conn: AsyncConnection, ctx: RequestContext, listing: dict[str, Any],
                        ids: list[uuid.UUID]) -> list[uuid.UUID]:
    ids = list(dict.fromkeys(ids))
    if not ids:
        return []
    owners = [listing["account_id"], *( [listing["managed_by_account_id"]] if listing.get("managed_by_account_id") else [])]
    n = await db.fetch_val(conn, """
        SELECT count(*) FROM media.assets WHERE id = ANY(:ids) AND kind = 'image' AND status = 'ready'
           AND owner_account_id = ANY(:owners)""", {"ids": ids, "owners": owners})
    if int(n or 0) != len(ids):
        raise _bad("some photos can't be used here", "bad_media", "photo_ids")
    return ids


async def add_room(ctx: RequestContext, listing_id: uuid.UUID, body: RoomIn) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id, lock=True)
        count = await db.fetch_val(conn, "SELECT count(*) FROM booking.stay_room_types WHERE listing_id = :l", {"l": listing_id})
        if int(count or 0) >= MAX_ROOM_TYPES:
            raise _bad(f"a place can have {MAX_ROOM_TYPES} room types at most", "too_many_rooms")
        photos = await _check_photos(conn, ctx, listing, body.photo_ids)
        values = body.model_dump(exclude={"beds", "photo_ids"})
        rid = await db.fetch_val(conn, f"""
            INSERT INTO booking.stay_room_types (listing_id, beds, photo_ids, {", ".join(values)})
            VALUES (:listing_id, CAST(:beds AS jsonb), CAST(:photos AS uuid[]), {", ".join(":" + c for c in values)})
            RETURNING id""",
            {"listing_id": listing_id, "beds": db.jsonb([b.model_dump() for b in body.beds]), "photos": photos, **values})
        await audit(conn, ctx, action="stay.room_add", target_type="listing", target_id=listing_id,
                    after={"room_type_id": str(rid), "name": body.name, "inventory": body.inventory})
        from vendii.modules.listing.service import show_in_search

        await show_in_search(conn, listing_id)
    return await get_setup(ctx, listing_id)


async def _room_of(conn: AsyncConnection, listing_id: uuid.UUID, room_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, "SELECT * FROM booking.stay_room_types WHERE id = :id AND listing_id = :l"
                                   + (" FOR UPDATE" if lock else ""), {"id": room_id, "l": listing_id})
    if row is None:
        raise NotFound("room type not found")
    return dict(row)


async def update_room(ctx: RequestContext, listing_id: uuid.UUID, room_id: uuid.UUID, body: RoomIn,
                      now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id, lock=True)
        await _room_of(conn, listing_id, room_id, lock=True)
        today = _today(now, listing["timezone"])
        # Fewer rooms than are already booked on some night would overbook those guests.
        peak = await db.fetch_val(conn, """
            SELECT coalesce(max(n), 0) FROM (
              SELECT d, sum(rooms) AS n FROM booking.stay_reservations r,
                     generate_series(greatest(lower(r.stay), CAST(:t AS date)), upper(r.stay) - 1, interval '1 day') d
               WHERE r.room_type_id = :id AND r.status IN ('awaiting_payment', 'confirmed', 'checked_in')
                 AND upper(r.stay) > CAST(:t AS date)
               GROUP BY d) x""", {"id": room_id, "t": today})
        if body.inventory < int(peak or 0):
            raise Conflict(f"{peak} of these rooms are already booked on some nights", code="rooms_in_use",
                           details={"booked": int(peak or 0)})
        photos = await _check_photos(conn, ctx, listing, body.photo_ids)
        values = body.model_dump(exclude={"beds", "photo_ids"})
        await db.execute(conn, f"""
            UPDATE booking.stay_room_types SET beds = CAST(:beds AS jsonb), photo_ids = CAST(:photos AS uuid[]),
                   {", ".join(f"{c} = :{c}" for c in values)}
             WHERE id = :room_id""",
            {"room_id": room_id, "beds": db.jsonb([b.model_dump() for b in body.beds]), "photos": photos, **values})
        await audit(conn, ctx, action="stay.room_update", target_type="listing", target_id=listing_id,
                    after={"room_type_id": str(room_id), "inventory": body.inventory, "price": body.base_price})
        from vendii.modules.listing.service import show_in_search

        await show_in_search(conn, listing_id)
    return await get_setup(ctx, listing_id)


async def delete_room(ctx: RequestContext, listing_id: uuid.UUID, room_id: uuid.UUID) -> dict[str, Any]:
    """A room type with reservations is taken off sale (kept for their records); one without is deleted."""
    async with db.transaction(ctx) as conn:
        await _host_listing(conn, ctx, listing_id, lock=True)
        await _room_of(conn, listing_id, room_id, lock=True)
        live = await db.fetch_val(conn, """
            SELECT count(*) FROM booking.stay_reservations WHERE room_type_id = :id AND status IN
              ('requested', 'awaiting_payment', 'confirmed', 'checked_in')""", {"id": room_id})
        if int(live or 0):
            raise Conflict("this room type has upcoming reservations; take it off sale instead", code="rooms_in_use")
        used = await db.fetch_val(conn, "SELECT 1 FROM booking.stay_reservations WHERE room_type_id = :id LIMIT 1",
                                  {"id": room_id})
        if used:
            await db.execute(conn, "UPDATE booking.stay_room_types SET active = false WHERE id = :id", {"id": room_id})
        else:
            await db.execute(conn, "DELETE FROM booking.stay_room_types WHERE id = :id", {"id": room_id})
        await audit(conn, ctx, action="stay.room_delete", target_type="listing", target_id=listing_id,
                    after={"room_type_id": str(room_id), "kept": bool(used)})
        from vendii.modules.listing.service import show_in_search

        await show_in_search(conn, listing_id)
    return await get_setup(ctx, listing_id)


async def set_rates(ctx: RequestContext, listing_id: uuid.UUID, body: RateIn) -> dict[str, Any]:
    """Set the price and rules for a stretch of nights. What was set before on those nights is replaced; nothing
    set (no price, no minimum, not closed) brings the room's own price back."""
    async with db.transaction(ctx) as conn:
        await _host_listing(conn, ctx, listing_id, lock=True)
        await _room_of(conn, listing_id, body.room_type_id, lock=True)
        rows = await db.fetch_all(conn, """
            DELETE FROM booking.stay_rates
             WHERE room_type_id = :rt AND days && daterange(CAST(:s AS date), CAST(:e AS date), '[)')
            RETURNING lower(days) AS s, upper(days) AS e, price, min_nights, closed, closed_to_arrival""",
            {"rt": body.room_type_id, "s": body.start, "e": body.end})
        pieces = []
        for r in rows:   # keep what lies outside the new stretch
            rs, re_ = _d(r["s"]), _d(r["e"])
            if rs < body.start:
                pieces.append((rs, body.start, r))
            if re_ > body.end:
                pieces.append((body.end, re_, r))
        if body.price is not None or body.min_nights is not None or body.closed or body.closed_to_arrival:
            pieces.append((body.start, body.end, {"price": body.price, "min_nights": body.min_nights,
                                                  "closed": body.closed, "closed_to_arrival": body.closed_to_arrival}))
        for s, e, r in pieces:
            await db.execute(conn, """
                INSERT INTO booking.stay_rates (room_type_id, days, price, min_nights, closed, closed_to_arrival)
                VALUES (:rt, daterange(CAST(:s AS date), CAST(:e AS date), '[)'), :p, :m, :c, :cta)""",
                {"rt": body.room_type_id, "s": s, "e": e, "p": r["price"], "m": r["min_nights"], "c": r["closed"],
                 "cta": r["closed_to_arrival"]})
        await audit(conn, ctx, action="stay.rates", target_type="listing", target_id=listing_id,
                    after={"room_type_id": str(body.room_type_id), "start": body.start.isoformat(),
                           "end": body.end.isoformat(), "price": body.price, "closed": body.closed})
    return await calendar(ctx, listing_id, body.start, body.end)


async def add_block(ctx: RequestContext, listing_id: uuid.UUID, body: BlockIn, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    if body.end <= body.start:
        raise _bad("the end comes before the start", "bad_dates", "end")
    async with db.transaction(ctx) as conn:
        listing = await _host_listing(conn, ctx, listing_id, lock=True)
        room = await _room_of(conn, listing_id, body.room_type_id, lock=True)
        if body.end <= _today(now, listing["timezone"]):
            raise _bad("those nights have passed", "time_passed", "end")
        nights = pricing.nights_between(body.start, body.end)
        held = (await _held(conn, [room["id"]], body.start, body.end))[room["id"]]
        if _free(room, nights, held) < body.rooms:
            raise Conflict("those rooms are booked on some of those nights", code="rooms_in_use")
        bid = await db.fetch_val(conn, """
            INSERT INTO booking.stay_blocks (room_type_id, days, rooms, reason, created_by)
            VALUES (:rt, daterange(CAST(:s AS date), CAST(:e AS date), '[)'), :n, :why, :u) RETURNING id""",
            {"rt": room["id"], "s": body.start, "e": body.end, "n": body.rooms,
             "why": (body.reason or "").strip() or None, "u": ctx.actor.user_id})
        await audit(conn, ctx, action="stay.block", target_type="listing", target_id=listing_id,
                    after={"block_id": str(bid), "rooms": body.rooms})
    return await calendar(ctx, listing_id, body.start, body.end)


async def remove_block(ctx: RequestContext, listing_id: uuid.UUID, block_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        await _host_listing(conn, ctx, listing_id, lock=True)
        row = await db.fetch_one(conn, """
            DELETE FROM booking.stay_blocks b USING booking.stay_room_types rt
             WHERE b.id = :id AND rt.id = b.room_type_id AND rt.listing_id = :l
            RETURNING lower(b.days) AS s, upper(b.days) AS e""", {"id": block_id, "l": listing_id})
        if row is None:
            raise NotFound("block not found")
        await audit(conn, ctx, action="stay.unblock", target_type="listing", target_id=listing_id,
                    after={"block_id": str(block_id)})
    return await calendar(ctx, listing_id, _d(row["s"]), _d(row["e"]))


async def calendar(ctx: RequestContext, listing_id: uuid.UUID, start: date, end: date) -> dict[str, Any]:
    """Each room type, night by night: price, rooms free, booked and blocked, minimum stay, closed."""
    if end <= start:
        raise _bad("the end comes before the start", "bad_dates", "end")
    end = min(end, start + timedelta(days=186))
    async with db.read_only() as conn:
        listing = await _host_listing(conn, ctx, listing_id)
        rooms = await _rooms(conn, listing_id)
        ids = [r["id"] for r in rooms]
        rates = await _rates(conn, ids, start, end)
        booked = await db.fetch_all(conn, """
            SELECT room_type_id, lower(stay) AS s, upper(stay) AS e, rooms FROM booking.stay_reservations
             WHERE room_type_id = ANY(:ids) AND status IN ('awaiting_payment', 'confirmed', 'checked_in')
               AND stay && daterange(CAST(:s AS date), CAST(:e AS date), '[)')""", {"ids": ids, "s": start, "e": end})
        blocks = await db.fetch_all(conn, """
            SELECT id, room_type_id, lower(days) AS s, upper(days) AS e, rooms, reason FROM booking.stay_blocks
             WHERE room_type_id = ANY(:ids) AND days && daterange(CAST(:s AS date), CAST(:e AS date), '[)')
             ORDER BY lower(days)""", {"ids": ids, "s": start, "e": end})
        nights = pricing.nights_between(start, end)
        out = []
        for room in rooms:
            b = [(_d(x["s"]), _d(x["e"]), int(x["rooms"])) for x in booked if x["room_type_id"] == room["id"]]
            k = [(_d(x["s"]), _d(x["e"]), int(x["rooms"])) for x in blocks if x["room_type_id"] == room["id"]]
            nb = pricing.free_rooms(0, nights, [(s, e, -n) for s, e, n in b])
            nk = pricing.free_rooms(0, nights, [(s, e, -n) for s, e, n in k])
            days = []
            for d in nights:
                rate = rates[room["id"]].get(d)
                days.append({"date": d.isoformat(), "price": pricing.night_price(room, d, rate),
                             "booked": nb[d], "blocked": nk[d], "free": max(0, int(room["inventory"]) - nb[d] - nk[d]),
                             "min_nights": rate.min_nights if rate and rate.min_nights else room["min_nights"],
                             "closed": bool(rate and rate.closed), "closed_to_arrival": bool(rate and rate.closed_to_arrival),
                             "seasonal": bool(rate and rate.price is not None)})
            out.append({"room": _room_out(room), "days": days})
        return {"listing_id": listing_id, "currency": listing["price_currency"], "start": start.isoformat(),
                "end": end.isoformat(), "rooms": out,
                "blocks": [{"id": x["id"], "room_type_id": x["room_type_id"], "start": _d(x["s"]).isoformat(),
                            "end": _d(x["e"]).isoformat(), "rooms": x["rooms"], "reason": x["reason"]} for x in blocks]}


# --- calendar feed ---------------------------------------------------------------------------------------------------

FEED_BACK_DAYS = 30      # nights before today that a feed still shows
FEED_AHEAD_DAYS = 548    # about 18 months ahead, what Booking.com and Airbnb read


async def rotate_room_ical(ctx: RequestContext, listing_id: uuid.UUID, room_id: uuid.UUID, *,
                           off: bool = False) -> dict[str, Any]:
    """A new private calendar address for a room type (the old one stops working), or none."""
    async with db.transaction(ctx) as conn:
        await _host_listing(conn, ctx, listing_id, lock=True)
        await _room_of(conn, listing_id, room_id, lock=True)
        await db.execute(conn, "UPDATE booking.stay_room_types SET ical_token = :t WHERE id = :id",
                         {"t": None if off else secrets.token_urlsafe(24), "id": room_id})
        await audit(conn, ctx, action="stay.ical", target_type="listing", target_id=listing_id,
                    after={"room_type_id": str(room_id), "on": not off})
    return await get_setup(ctx, listing_id)


def busy_runs(nights: list[date], busy: set[date]) -> list[tuple[date, date]]:
    """Pure: consecutive busy nights joined into [check-in, check-out) stretches."""
    out: list[tuple[date, date]] = []
    for d in nights:
        if d not in busy:
            continue
        if out and out[-1][1] == d:
            out[-1] = (out[-1][0], d + timedelta(days=1))
        else:
            out.append((d, d + timedelta(days=1)))
    return out


async def room_ical(token: str, now: datetime | None = None) -> str:
    """The nights a room type can't be booked: every room of it taken or blocked, or closed to sale. No guest data."""
    from vendii.modules.listing.rentals import ical_calendar

    now = now or datetime.now(UTC)
    if not re.fullmatch(r"[A-Za-z0-9_-]{24,64}", token):
        raise NotFound("calendar not found")
    async with db.read_only() as conn:
        room = await db.fetch_one(conn, """
            SELECT rt.*, coalesce(co.timezone, 'UTC') AS listing_tz, l.public_code FROM booking.stay_room_types rt
              JOIN listing.listings l ON l.id = rt.listing_id
              LEFT JOIN geo.countries co ON co.code = l.country_code
             WHERE rt.ical_token = :t AND l.deleted_at IS NULL""", {"t": token})
        if room is None:
            raise NotFound("calendar not found")
        start = _today(now, room["listing_tz"]) - timedelta(days=FEED_BACK_DAYS)
        end = start + timedelta(days=FEED_BACK_DAYS + FEED_AHEAD_DAYS)
        held = await _held(conn, [room["id"]], start, end)
        rates = await _rates(conn, [room["id"]], start, end)
    nights = pricing.nights_between(start, end)
    free = pricing.free_rooms(int(room["inventory"]), nights, held[room["id"]])
    closed = {d for d, r in rates[room["id"]].items() if r.closed}
    busy = {d for d in nights if free[d] <= 0 or d in closed or not room["active"]}
    events = [(f"{room['id']}-{s.isoformat()}@vendii", s, e, "Not available") for s, e in busy_runs(nights, busy)]
    return ical_calendar(f"VENDII {room['public_code']} · {room['name']}", events, now)


# --- what guests see ------------------------------------------------------------------------------------------------

def _policies(prop: dict[str, Any]) -> dict[str, Any]:
    keys = ("property_type", "stars", "instant_book", "payment_methods", "cancellation", "weekly_discount_pct",
            "monthly_discount_pct", "cleaning_fee", "city_tax", "city_tax_basis", "deposit_amount", "children_allowed",
            "min_checkin_age", "pets", "pet_fee", "smoking", "parties", "amenities", "languages", "rules",
            "notice_days", "horizon_days", "respond_hours")
    out = {k: prop[k] for k in keys}
    for k in TIME_KEYS:
        out[k] = _hhmm(prop[k])
    return out


async def _review_summary(conn: AsyncConnection, listing_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    if not listing_ids:
        return {}
    rows = await db.fetch_all(conn, """
        SELECT r.listing_id, count(*) AS n, avg(rv.overall) AS overall,
               avg((rv.dimensions ->> 'cleanliness')::numeric) AS cleanliness,
               avg((rv.dimensions ->> 'comfort')::numeric) AS comfort,
               avg((rv.dimensions ->> 'location')::numeric) AS location,
               avg((rv.dimensions ->> 'facilities')::numeric) AS facilities,
               avg((rv.dimensions ->> 'staff')::numeric) AS staff,
               avg((rv.dimensions ->> 'value')::numeric) AS value
          FROM reputation.reviews rv JOIN booking.stay_reservations r ON r.id = rv.stay_reservation_id
         WHERE r.listing_id = ANY(:ids) AND rv.subject_role = 'host' AND rv.status = 'published'
         GROUP BY r.listing_id""", {"ids": listing_ids})
    out = {}
    for r in rows:
        # Shown out of 10, the way guests compare places.
        def ten(v: Any) -> float | None:
            return round(float(v) * 2, 1) if v is not None else None
        out[r["listing_id"]] = {"count": int(r["n"]), "score": ten(r["overall"]),
                                "scores": {k: ten(r[k]) for k in REVIEW_SCORES if r[k] is not None}}
    return out


def _offers(room: dict[str, Any], prop: dict[str, Any], listing: dict[str, Any], *, check_in: date, check_out: date,
            adults: int, children: int, rooms: int, rates: dict[date, Rate], free: int) -> dict[str, Any]:
    """What one room type costs for the stay asked, with each rate the owner offers, or why it can't be booked."""
    base = {"available": free, "offers": [], "reason": None}
    if free < rooms:
        base["reason"] = "sold_out"
        return base
    offers = []
    plans = ["standard"] + (["non_refundable"] if room.get("nonref_discount_pct") else [])
    for plan in plans:
        try:
            q = pricing.quote(room=room, prop=prop, check_in=check_in, check_out=check_out, adults=adults,
                              children=children, rooms=rooms, rate_plan=plan, rates=rates,
                              check_in_at=_at(check_in, prop["check_in_from"], listing["timezone"]))
        except StayError as e:
            base["reason"] = e.code
            base["limit"] = e.value
            return base
        offers.append({"rate_plan": plan, "total": q.total, "per_night": round(q.total / q.nights),
                       "free_until": q.free_until.isoformat() if q.free_until else None,
                       "breakfast_included": q.breakfast_included, "city_tax": q.city_tax, "quote": q.as_dict()})
    base["offers"] = offers
    return base


async def property_page(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, *, check_in: date | None = None,
                        check_out: date | None = None, adults: int = 2, children: int = 0, rooms: int = 1,
                        now: datetime | None = None) -> dict[str, Any]:
    """A property for guests: its policies and rooms, and for the dates asked, what each room costs and how many are
    left. Without dates it shows the room prices and the nights that are fully booked in the next 90 days."""
    from vendii.modules.media.service import public_url

    now = now or datetime.now(UTC)
    async with db.read_only() as conn:
        listing = await _listing(conn, listing_id)
        if not _stayable(listing) or listing["status"] not in LIVE_LISTING:
            raise NotFound("this place isn't taking bookings")
        prop = await _property(conn, listing)
        if not prop["enabled"]:
            raise NotAvailable("this place isn't taking bookings now", code="bookings_paused")
        room_rows = await _rooms(conn, listing_id, active_only=True)
        ids = [r["id"] for r in room_rows]
        today = _today(now, listing["timezone"])
        span_start, span_end = (check_in, check_out) if check_in and check_out else (today, today + timedelta(days=90))
        if check_in and check_out:
            _check_window(prop, listing, check_in, check_out, now)
        rates = await _rates(conn, ids, span_start, span_end)
        held = await _held(conn, ids, span_start, span_end)
        photos: dict[str, str] = {}
        all_photo_ids = [p for r in room_rows for p in (r["photo_ids"] or [])]
        if all_photo_ids:
            prow = await db.fetch_all(conn, """
                SELECT a.id, v.storage_key FROM media.assets a
                  JOIN media.variants v ON v.asset_id = a.id AND v.variant = 'card_640'
                 WHERE a.id = ANY(:ids) AND a.status = 'ready'""", {"ids": all_photo_ids})
            photos = {str(p["id"]): public_url(settings, p["storage_key"]) for p in prow}
        nights = pricing.nights_between(span_start, span_end)
        out_rooms = []
        full_nights: set[date] | None = None
        for room in room_rows:
            info = _room_out(room)
            info["photos"] = [photos[p] for p in info.pop("photo_ids") if p in photos]
            if check_in and check_out:
                info.update(_offers(room, prop, listing, check_in=check_in, check_out=check_out, adults=adults,
                                    children=children, rooms=rooms, rates=rates[room["id"]],
                                    free=_free(room, nights, held[room["id"]])))
            else:
                per = pricing.free_rooms(int(room["inventory"]), nights, held[room["id"]])
                sold = {d for d, n in per.items() if n <= 0 or (rates[room["id"]].get(d) and rates[room["id"]][d].closed)}
                full_nights = sold if full_nights is None else full_nights & sold
                info["from_price"] = min(pricing.night_price(room, d, rates[room["id"]].get(d)) for d in nights)
            out_rooms.append(info)
        summary = (await _review_summary(conn, [listing_id])).get(listing_id)
        return {"listing_id": listing_id, "code": listing["public_code"], "title": listing["title"],
                "currency": listing["price_currency"], "timezone": listing["timezone"], "policies": _policies(prop),
                "rooms": out_rooms, "reviews": summary, "card": await _card_open(settings, ctx),
                "stay": {"check_in": check_in.isoformat(), "check_out": check_out.isoformat(), "adults": adults,
                         "children": children, "rooms": rooms, "nights": len(nights)} if check_in and check_out else None,
                "full_nights": sorted(d.isoformat() for d in (full_nights or set())) if not (check_in and check_out) else None}


async def make_quote(ctx: RequestContext, listing_id: uuid.UUID, body: StayIn, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.read_only() as conn:
        listing = await _listing(conn, listing_id)
        if not _stayable(listing):
            raise NotFound("this place isn't taking bookings")
        prop = await _property(conn, listing)
        _check_window(prop, listing, body.check_in, body.check_out, now)
        room = await _room_of(conn, listing_id, body.room_type_id)
        if not room["active"]:
            raise NotAvailable("this room isn't for sale now", code="room_closed")
        rates = (await _rates(conn, [room["id"]], body.check_in, body.check_out))[room["id"]]
        q = _quote(room, prop, listing, body, rates)
        held = (await _held(conn, [room["id"]], body.check_in, body.check_out))[room["id"]]
        free = _free(room, pricing.nights_between(body.check_in, body.check_out), held)
        return {"quote": q.as_dict(), "currency": listing["price_currency"], "available": free,
                "enough": free >= body.rooms, "instant": bool(prop["instant_book"]),
                "payment_methods": prop["payment_methods"], "cancellation": prop["cancellation"]}


async def book(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, body: BookIn,
               now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    guest = ctx.actor.require_account()
    card_open = await _card_open(settings, ctx) if body.payment_method == "card" else False
    async with db.transaction(ctx) as conn:
        listing = await _listing(conn, listing_id)
        if not _stayable(listing):
            raise NotAvailable("this place isn't taking bookings", code="not_for_stays")
        if listing["status"] not in LIVE_LISTING:
            raise NotAvailable("this place isn't taking bookings now", code="listing_closed")
        prop = await _property(conn, listing)
        if not prop["enabled"]:
            raise NotAvailable("this place isn't taking bookings now", code="bookings_paused")
        if guest in _hosts(listing) or await _can_host(conn, ctx, listing):
            raise _bad("this is your own place", "own_listing")
        if body.payment_method not in prop["payment_methods"]:
            raise _bad("this place doesn't take that payment", "payment_not_accepted", "payment_method")
        if body.payment_method == "card" and not card_open:
            from vendii.modules.promotions.payments import payments_unavailable

            raise payments_unavailable()
        max_rooms = await setting_int(conn, "stays.max_rooms", 10, lo=1, hi=50)
        if body.rooms > max_rooms:
            raise _bad(f"book {max_rooms} rooms at most at once", "too_many_rooms", "rooms")
        _check_window(prop, listing, body.check_in, body.check_out, now)
        # Lock the room type: guests booking it at the same moment wait their turn, so the last room goes once.
        room = await _room_of(conn, listing_id, body.room_type_id, lock=True)
        if not room["active"]:
            raise NotAvailable("this room isn't for sale now", code="room_closed")
        rates = (await _rates(conn, [room["id"]], body.check_in, body.check_out))[room["id"]]
        q = _quote(room, prop, listing, body, rates)
        nights = pricing.nights_between(body.check_in, body.check_out)
        held = (await _held(conn, [room["id"]], body.check_in, body.check_out))[room["id"]]
        if _free(room, nights, held) < body.rooms:
            raise Conflict("not enough rooms are free on those nights", code="not_available")
        open_mine = await db.fetch_val(conn, """
            SELECT count(*) FROM booking.stay_reservations WHERE guest_account_id = :a AND status = 'requested'""",
            {"a": guest})
        if int(open_mine or 0) >= 5:
            raise Conflict("you have too many open requests; wait for answers first", code="too_many_requests")
        check_in_at = _at(body.check_in, prop["check_in_from"], listing["timezone"])
        instant = bool(prop["instant_book"])
        if instant:
            status = "awaiting_payment" if body.payment_method == "card" else "confirmed"
        else:
            status = "requested"
        pay_minutes = await setting_int(conn, "stays.payment_minutes", 30, lo=10, hi=1440)
        respond_by = min(now + timedelta(hours=int(prop["respond_hours"])), check_in_at) if not instant else None
        payment_by = (now + timedelta(minutes=pay_minutes)) if status == "awaiting_payment" else None
        fee = pricing.platform_fee(q.total, float(await _fee_pct(conn)))
        rid = await db.fetch_val(conn, """
            INSERT INTO booking.stay_reservations
              (code, listing_id, room_type_id, rooms, host_account_id, guest_account_id, guest_user_id, stay, nights,
               adults, children, rate_plan, breakfast, quote, currency, total, pay_at_property, payment_method,
               platform_fee, status, respond_by, payment_by, guest_name, arrival_time, special_requests)
            VALUES (:code, :l, :rt, :rooms, :host, :guest, :gu, daterange(CAST(:ci AS date), CAST(:co AS date), '[)'),
                    :nights, :adults, :children, :plan, :bf, CAST(:quote AS jsonb), :cur, :total, :tax, :pm, :fee,
                    :status, :rb, :pb, :name, :arr, :req)
            RETURNING id""",
            {"code": _code(), "l": listing_id, "rt": room["id"], "rooms": body.rooms, "host": listing["account_id"],
             "guest": guest, "gu": ctx.actor.user_id, "ci": body.check_in, "co": body.check_out, "nights": q.nights,
             "adults": body.adults, "children": body.children, "plan": body.rate_plan, "bf": body.breakfast,
             "quote": db.jsonb(q.as_dict()), "cur": listing["price_currency"], "total": q.total, "tax": q.city_tax,
             "pm": body.payment_method, "fee": fee, "status": status, "rb": respond_by, "pb": payment_by,
             "name": (body.guest_name or "").strip() or None, "arr": body.arrival_time,
             "req": (body.special_requests or "").strip() or None})
        await audit(conn, ctx, action="stay.book", target_type="listing", target_id=listing_id,
                    after={"reservation_id": str(rid), "status": status, "nights": q.nights, "rooms": body.rooms,
                           "total": q.total, "payment": body.payment_method})
        res = await _res(conn, rid)
        if status == "requested":
            await _notify(conn, _hosts(listing), "stay_requested", res, email=True)
        else:
            await _notify(conn, _hosts(listing), "stay_booked", res, email=True)
            if status == "confirmed":
                await _notify(conn, [guest], "stay_confirmed", res, email=True)
        await _ledger(conn, rid, now)
        return await _out(conn, ctx, res)


# --- reading reservations -----------------------------------------------------------------------------------------

async def _res(conn: AsyncConnection, res_id: uuid.UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await db.fetch_one(conn, RES_SQL + " WHERE r.id = :id" + (" FOR UPDATE OF r" if lock else ""), {"id": res_id})
    if row is None:
        raise NotFound("reservation not found")
    return _norm(dict(row))


def _norm(r: dict[str, Any]) -> dict[str, Any]:
    r["check_in"], r["check_out"] = _d(r["check_in"]), _d(r["check_out"])
    for k in ("check_in_from", "check_in_until", "check_out_until", "arrival_time"):
        r[k] = _t(r[k])
    return r


def _listing_of(res: dict[str, Any]) -> dict[str, Any]:
    return {"id": res["listing_id"], "account_id": res["listing_account_id"],
            "managed_by_account_id": res["managed_by_account_id"]}


async def _side(conn: AsyncConnection, ctx: RequestContext, res: dict[str, Any]) -> Role:
    if ctx.actor.account_id is not None and ctx.actor.account_id == res["guest_account_id"]:
        return "guest"
    if await _can_host(conn, ctx, _listing_of(res)):
        return "host"
    raise NotFound("reservation not found")


def _check_in_at(res: dict[str, Any]) -> datetime:
    return _at(res["check_in"], res["check_in_from"], res["timezone"])


def _check_out_at(res: dict[str, Any]) -> datetime:
    return _at(res["check_out"], res["check_out_until"], res["timezone"])


async def _out(conn: AsyncConnection, ctx: RequestContext, r: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    from vendii.config import get_settings
    from vendii.modules.media.service import public_url

    now = now or datetime.now(UTC)
    side = await _side(conn, ctx, r)
    st = r["status"]
    actions: list[str] = []
    arrives, leaves = _check_in_at(r), _check_out_at(r)
    if side == "host":
        if st == "requested":
            actions += ["accept", "decline"]
        if st in ("awaiting_payment", "confirmed"):
            actions.append("cancel")
        ready = r["payment_method"] == "cash" or r["payment_status"] == "paid"
        if st == "confirmed" and ready and now >= arrives - timedelta(hours=12):
            actions.append("check_in")
        if st == "confirmed" and now >= arrives:
            actions.append("no_show")
        if st == "checked_in":
            actions.append("check_out")
    else:
        if st in OPEN:
            actions.append("cancel")
        if st == "awaiting_payment" and r["payment_method"] == "card":
            actions.append("pay")
    if st == "completed":
        reviewed = await db.fetch_val(conn, "SELECT 1 FROM reputation.reviews WHERE stay_reservation_id = :r "
                                            "AND reviewer_account_id = :a", {"r": r["id"], "a": ctx.actor.account_id})
        if not reviewed:
            actions.append("review")
    refund_now = None
    if side == "guest" and st in OPEN and r["payment_status"] == "paid":
        refund_now = pricing.refund(policy=r["cancellation"], rate_plan=r["rate_plan"], paid=int(r["total"]),
                                    nights=int(r["nights"]), now=now, check_in_at=arrives)
    cover = public_url(get_settings(), r["cover_key"]) if r.get("cover_key") else None
    return {
        "id": r["id"], "code": r["code"], "status": st, "role": side,
        "listing": {"id": r["listing_id"], "code": r["public_code"], "title": r["title"], "cover": cover,
                    "type": r["property_type"]},
        "room": {"id": r["room_type_id"], "name": r["room_name"], "kind": r["room_kind"]}, "rooms": r["rooms"],
        "check_in": r["check_in"].isoformat(), "check_out": r["check_out"].isoformat(), "nights": r["nights"],
        "arrives_at": arrives, "leaves_at": leaves, "check_in_until": _hhmm(r["check_in_until"]),
        "adults": r["adults"], "children": r["children"], "rate_plan": r["rate_plan"], "breakfast": r["breakfast"],
        "quote": r["quote"], "currency": r["currency"], "total": r["total"], "pay_at_property": r["pay_at_property"],
        "payment": {"method": r["payment_method"], "status": r["payment_status"], "test": r["paid_test"],
                    "pay_by": r["payment_by"], "refund": r["refund_amount"]},
        "payout": {"fee": r["platform_fee"], "net": int(r["total"]) - int(r["refund_amount"]) - int(r["platform_fee"])}
        if side == "host" else None,
        "guest": {"id": r["guest_account_id"], "name": r["guest_name"] or r["guest_account_name"],
                  "handle": r["guest_handle"], "arrival_time": _hhmm(r["arrival_time"]),
                  "requests": r["special_requests"]},
        "host": {"id": r["host_account_id"], "name": r["host_name"], "handle": r["host_handle"]},
        "cancellation": r["cancellation"], "respond_by": r["respond_by"], "closed_reason": r["closed_reason"],
        "cancelled_by": r["cancelled_by"], "refund_if_cancelled": refund_now, "actions": actions,
        "created_at": r["created_at"],
    }


async def get(ctx: RequestContext, res_id: uuid.UUID) -> dict[str, Any]:
    async with db.read_only() as conn:
        r = await _res(conn, res_id)
        return await _out(conn, ctx, r)


async def mine(ctx: RequestContext, *, role: Role, scope: Literal["upcoming", "past"] = "upcoming",
               limit: int = 50, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    me = ctx.actor.require_account()
    upcoming = ("(r.status IN ('requested','awaiting_payment','confirmed','checked_in') "
                "AND upper(r.stay) >= CAST(:today AS date) - 1)")
    when = upcoming if scope == "upcoming" else f"NOT {upcoming}"
    async with db.read_only() as conn:
        who = "r.guest_account_id = :me" if role == "guest" else "(r.host_account_id = :me OR l.managed_by_account_id = :me)"
        rows = await db.fetch_all(conn, RES_SQL + f"""
             WHERE {who} AND {when}
             ORDER BY lower(r.stay) {"ASC" if scope == "upcoming" else "DESC"}, r.created_at LIMIT :lim""",
            {"me": me, "today": now.astimezone(UTC).date(), "lim": limit})
        items = []
        for r in rows:
            try:
                items.append(await _out(conn, ctx, _norm(dict(r)), now))
            except NotFound:      # a company's agent who doesn't handle this place
                continue
    return {"items": items}


# --- the property answers, and the stay runs ----------------------------------------------------------------------

async def _host_res(conn: AsyncConnection, ctx: RequestContext, res_id: uuid.UUID) -> dict[str, Any]:
    r = await _res(conn, res_id, lock=True)
    if not await _can_host(conn, ctx, _listing_of(r)):
        if ctx.actor.account_id == r["guest_account_id"]:
            raise Forbidden("only the property's side can do this")
        raise NotFound("reservation not found")
    return r


async def accept(settings: Settings, ctx: RequestContext, res_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _host_res(conn, ctx, res_id)
        if r["status"] != "requested":
            raise Conflict("this request isn't open any more", code="reservation_closed")
        arrives = _check_in_at(r)
        if arrives <= now:
            raise Conflict("the check-in time has passed", code="time_passed")
        room = await _room_of(conn, r["listing_id"], r["room_type_id"], lock=True)
        nights = pricing.nights_between(r["check_in"], r["check_out"])
        held = (await _held(conn, [room["id"]], r["check_in"], r["check_out"]))[room["id"]]
        if _free(room, nights, held) < int(r["rooms"]):
            raise Conflict("not enough rooms are free on those nights any more", code="not_available")
        card = r["payment_method"] == "card"
        pay_minutes = await setting_int(conn, "stays.payment_minutes", 30, lo=10, hi=1440)
        pay_by = min(now + timedelta(minutes=max(pay_minutes, 24 * 60)), arrives) if card else None
        await db.execute(conn, """
            UPDATE booking.stay_reservations SET status = :st, payment_by = :pb, respond_by = NULL WHERE id = :id""",
            {"st": "awaiting_payment" if card else "confirmed", "pb": pay_by, "id": res_id})
        await audit(conn, ctx, action="stay.accept", target_type="stay_reservation", target_id=res_id)
        # Requests for the same nights that the rooms left can't serve any more are declined now.
        others = await db.fetch_all(conn, """
            SELECT id, lower(stay) AS s, upper(stay) AS e, rooms FROM booking.stay_reservations
             WHERE room_type_id = :rt AND status = 'requested' AND id <> :id
               AND stay && daterange(CAST(:s AS date), CAST(:e AS date), '[)')""",
            {"rt": room["id"], "id": res_id, "s": r["check_in"], "e": r["check_out"]})
        for o in others:
            os_, oe = _d(o["s"]), _d(o["e"])
            onights = pricing.nights_between(os_, oe)
            oheld = (await _held(conn, [room["id"]], os_, oe))[room["id"]]
            if _free(room, onights, oheld) < int(o["rooms"]):
                await db.execute(conn, "UPDATE booking.stay_reservations SET status = 'declined', closed_reason = 'dates_taken', "
                                       "respond_by = NULL WHERE id = :id", {"id": o["id"]})
                other = await _res(conn, o["id"])
                await _notify(conn, [other["guest_account_id"]], "stay_declined", other, email=True)
        r = await _res(conn, res_id)
        await _notify(conn, [r["guest_account_id"]], "stay_accepted_pay" if card else "stay_confirmed", r, email=True)
        await _ledger(conn, res_id, now)
        return await _out(conn, ctx, r, now)


async def decline(ctx: RequestContext, res_id: uuid.UUID, reason: str | None) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        r = await _host_res(conn, ctx, res_id)
        if r["status"] != "requested":
            raise Conflict("this request isn't open any more", code="reservation_closed")
        await db.execute(conn, "UPDATE booking.stay_reservations SET status = 'declined', closed_reason = :why, "
                               "respond_by = NULL WHERE id = :id", {"id": res_id, "why": (reason or "").strip()[:500] or None})
        await audit(conn, ctx, action="stay.decline", target_type="stay_reservation", target_id=res_id)
        r = await _res(conn, res_id)
        await _notify(conn, [r["guest_account_id"]], "stay_declined", r, email=True)
        await _ledger(conn, res_id, None)
        return await _out(conn, ctx, r)


async def cancel(ctx: RequestContext, res_id: uuid.UUID, reason: str | None, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _res(conn, res_id, lock=True)
        side = await _side(conn, ctx, r)
        if r["status"] not in OPEN:
            raise Conflict("this reservation can't be cancelled any more", code="reservation_closed")
        paid = int(r["total"]) if r["payment_status"] == "paid" else 0
        back = pricing.refund(policy=r["cancellation"], rate_plan=r["rate_plan"], paid=paid, nights=int(r["nights"]),
                              now=now, check_in_at=_check_in_at(r), by=side)
        kept = paid - back
        fee = pricing.platform_fee(kept, float(await _fee_pct(conn))) if kept else 0
        await db.execute(conn, """
            UPDATE booking.stay_reservations
               SET status = 'cancelled', cancelled_by = :by, closed_reason = :why, refund_amount = :back,
                   kept_amount = :kept, platform_fee = :fee,
                   payment_status = CASE WHEN :paid = 0 THEN payment_status WHEN :back >= :paid THEN 'refunded'
                                         WHEN :back > 0 THEN 'partly_refunded' ELSE payment_status END,
                   respond_by = NULL, payment_by = NULL
             WHERE id = :id""",
            {"id": res_id, "by": side, "why": (reason or "").strip()[:500] or None, "back": back, "paid": paid,
             "kept": kept, "fee": fee})
        await audit(conn, ctx, action="stay.cancel", target_type="stay_reservation", target_id=res_id,
                    after={"by": side, "refund": back})
        r = await _res(conn, res_id)
        to = [r["guest_account_id"]] if side == "host" else _hosts(_listing_of(r))
        await _notify(conn, to, "stay_cancelled", r, email=True)
        await _ledger(conn, res_id, now)
        return await _out(conn, ctx, r, now)


async def pay_test(settings: Settings, ctx: RequestContext, res_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    """Card payment in test mode: no money moves. Only where test payments are allowed; a real provider replaces
    this once it is set up."""
    now = now or datetime.now(UTC)
    if not await _card_open(settings, ctx):
        from vendii.modules.promotions.payments import payments_unavailable

        raise payments_unavailable()
    async with db.transaction(ctx) as conn:
        r = await _res(conn, res_id, lock=True)
        if ctx.actor.account_id != r["guest_account_id"]:
            raise NotFound("reservation not found")
        if r["status"] != "awaiting_payment" or r["payment_method"] != "card":
            raise Conflict("nothing to pay on this reservation", code="nothing_to_pay")
        if r["payment_by"] and r["payment_by"] < now:
            raise Conflict("the time to pay ran out; book again", code="payment_expired")
        await db.execute(conn, """
            UPDATE booking.stay_reservations SET status = 'confirmed', payment_status = 'paid', paid_test = true,
                   paid_at = :now, payment_by = NULL WHERE id = :id""", {"id": res_id, "now": now})
        await audit(conn, ctx, action="stay.pay_test", target_type="stay_reservation", target_id=res_id,
                    after={"total": r["total"]})
        r = await _res(conn, res_id)
        await _notify(conn, [r["guest_account_id"]], "stay_confirmed", r, email=True)
        await _notify(conn, _hosts(_listing_of(r)), "stay_paid", r)
        await _ledger(conn, res_id, now)
        return await _out(conn, ctx, r, now)


async def check_in(ctx: RequestContext, res_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _host_res(conn, ctx, res_id)
        if r["status"] != "confirmed":
            raise Conflict("this reservation isn't waiting for check-in", code="not_ready")
        if r["payment_method"] == "card" and r["payment_status"] != "paid":
            raise Conflict("this reservation isn't paid", code="not_paid")
        if now < _check_in_at(r) - timedelta(hours=12):
            raise Conflict("it's too early to check this guest in", code="too_early")
        await db.execute(conn, "UPDATE booking.stay_reservations SET status = 'checked_in', checked_in_at = :now "
                               "WHERE id = :id", {"id": res_id, "now": now})
        await audit(conn, ctx, action="stay.check_in", target_type="stay_reservation", target_id=res_id)
        r = await _res(conn, res_id)
        await _ledger(conn, res_id, now)
        return await _out(conn, ctx, r, now)


async def check_out(ctx: RequestContext, res_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    """The guest left: the stay is complete, its payout (card) or the fee owed (cash) falls due, reviews open."""
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _host_res(conn, ctx, res_id)
        if r["status"] != "checked_in":
            raise Conflict("this guest isn't checked in", code="not_checked_in")
        await db.execute(conn, "UPDATE booking.stay_reservations SET status = 'completed' WHERE id = :id", {"id": res_id})
        await audit(conn, ctx, action="stay.check_out", target_type="stay_reservation", target_id=res_id)
        r = await _res(conn, res_id)
        await _notify(conn, [r["guest_account_id"]], "stay_review", r, email=True)
        await _ledger(conn, res_id, now)
        return await _out(conn, ctx, r, now)


async def no_show(ctx: RequestContext, res_id: uuid.UUID, now: datetime | None = None) -> dict[str, Any]:
    """The guest never came. A card stay is kept in full, like a late cancellation; a cash stay closes with nothing."""
    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _host_res(conn, ctx, res_id)
        if r["status"] != "confirmed":
            raise Conflict("only a confirmed stay can be marked as a no-show", code="not_ready")
        if now < _check_in_at(r):
            raise Conflict("the guest can still arrive", code="too_early")
        kept = int(r["total"]) if r["payment_status"] == "paid" else 0
        fee = pricing.platform_fee(kept, float(await _fee_pct(conn))) if kept else 0
        await db.execute(conn, """
            UPDATE booking.stay_reservations SET status = 'no_show', kept_amount = :kept, platform_fee = :fee
             WHERE id = :id""", {"id": res_id, "kept": kept, "fee": fee})
        await audit(conn, ctx, action="stay.no_show", target_type="stay_reservation", target_id=res_id,
                    after={"kept": kept})
        r = await _res(conn, res_id)
        await _notify(conn, [r["guest_account_id"]], "stay_no_show", r, email=True)
        await _ledger(conn, res_id, now)
        return await _out(conn, ctx, r, now)


async def _publish_reviews(conn: AsyncConnection, ids: list[uuid.UUID]) -> int:
    from vendii.modules.notify.service import notify
    from vendii.modules.reputation.service import recompute

    rows = await db.fetch_all(conn, """
        UPDATE reputation.reviews r SET status = 'published' FROM booking.stay_reservations sr
         WHERE r.id = ANY(:ids) AND r.status = 'pending' AND sr.id = r.stay_reservation_id
        RETURNING r.subject_account_id, r.subject_role, sr.code, sr.id AS res_id""", {"ids": ids})
    for r in rows:
        await recompute(conn, r["subject_account_id"], r["subject_role"])
        await notify(conn, account_id=r["subject_account_id"], kind="review_published",
                     title_key="notify.review_published", params={"code": r["code"]},
                     link=f"/account/stays?id={r['res_id']}")
    return len(rows)


async def review(ctx: RequestContext, res_id: uuid.UUID, body: ReviewIn, now: datetime | None = None) -> dict[str, Any]:
    """Guests score the place (overall and six scores); the property reviews the guest (overall). Both stay hidden
    until both wrote or the review window closes."""
    from vendii.modules.reputation.service import _window

    now = now or datetime.now(UTC)
    async with db.transaction(ctx) as conn:
        r = await _res(conn, res_id, lock=True)
        side = await _side(conn, ctx, r)
        if r["status"] != "completed":
            raise Conflict("reviews open once the stay is over", code="not_finished")
        me = ctx.actor.require_account()
        subject, role = ((r["host_account_id"], "host") if side == "guest" else (r["guest_account_id"], "guest"))
        window = await _window(conn)
        try:
            async with conn.begin_nested():
                await db.execute(conn, """
                    INSERT INTO reputation.reviews (stay_reservation_id, reviewer_account_id, subject_account_id,
                                                    subject_role, overall, dimensions, body, publish_after)
                    VALUES (:r, :me, :s, :role, :o, CAST(:dims AS jsonb), :b, :pa)""",
                    {"r": res_id, "me": me, "s": subject, "role": role, "o": body.overall,
                     "dims": db.jsonb(body.scores if side == "guest" else {}),
                     "b": (body.body or "").strip()[:2000] or None, "pa": now + timedelta(days=window)})
        except DBAPIError:
            raise Conflict("you already reviewed this stay", code="already_reviewed") from None
        both = await db.fetch_all(conn, "SELECT id FROM reputation.reviews WHERE stay_reservation_id = :r "
                                        "AND status = 'pending'", {"r": res_id})
        if len(both) >= 2:  # double-blind: both wrote, both publish now
            await _publish_reviews(conn, [b["id"] for b in both])
        return await _out(conn, ctx, await _res(conn, res_id), now)


# --- search ---------------------------------------------------------------------------------------------------------

class SearchFilters(pydantic.BaseModel):
    """What a guest can narrow places down by, besides the place, the dates and the guests."""
    types: list[str] = []
    stars: list[int] = []
    amenities: list[str] = []
    price_max: int | None = None            # the whole stay, in the country's currency (minor units)
    free_cancellation: bool = False
    breakfast: bool = False
    pay_at_property: bool = False
    instant: bool = False
    score_min: float | None = None          # out of 10
    bbox: tuple[float, float, float, float] | None = None
    sort: Literal["recommended", "price_asc", "price_desc", "score", "stars"] = "recommended"


CANDIDATES_SQL = """
SELECT d.listing_id, d.card, d.published_at, d.promotion_level, d.quality_score, l.price_currency,
       coalesce(p.property_type, '') AS ptype
  FROM search.listing_documents d
  JOIN listing.listings l ON l.id = d.listing_id
  LEFT JOIN booking.stay_properties p ON p.listing_id = l.id
 WHERE d.status = 'active' AND d.group_lead AND d.country_code = :cc AND d.sector_key = 'real_estate'
   AND d.transaction_type = 'rent_short' AND coalesce(p.enabled, true)
   AND EXISTS (SELECT 1 FROM booking.stay_room_types rt WHERE rt.listing_id = l.id AND rt.active)
   AND (CAST(:loc AS text) IS NULL OR d.location_path <@ CAST(:loc AS ltree))
   AND (CAST(:w AS float8) IS NULL OR (
          jsonb_typeof(d.card #> '{map,lat}') = 'number'
          AND (d.card #>> '{map,lng}')::float8 BETWEEN CAST(:w AS float8) AND CAST(:e2 AS float8)
          AND (d.card #>> '{map,lat}')::float8 BETWEEN CAST(:s2 AS float8) AND CAST(:n AS float8)))
   AND (NOT CAST(:instant AS boolean) OR coalesce(p.instant_book, true))
   AND (NOT CAST(:payprop AS boolean) OR 'cash' = ANY(coalesce(p.payment_methods, ARRAY['card'])))
   AND (cardinality(CAST(:stars AS int[])) = 0 OR p.stars = ANY(CAST(:stars AS int[])))
   AND (cardinality(CAST(:amen AS text[])) = 0 OR coalesce(p.amenities, '{}') @> CAST(:amen AS text[]))
 ORDER BY d.promotion_level DESC NULLS LAST, d.quality_score DESC NULLS LAST, d.published_at DESC
 LIMIT 400"""


async def search(settings: Settings, ctx: RequestContext, *, check_in: date, check_out: date, adults: int = 2,
                 children: int = 0, rooms: int = 1, location: str | None = None, filters: SearchFilters | None = None,
                 limit: int = 24, offset: int = 0, now: datetime | None = None) -> dict[str, Any]:
    """Places with enough free rooms for every night asked, each priced for the whole stay (its cheapest room type
    that fits the guests), in the visitor's country."""
    from vendii.modules.search.router import _card

    now = now or datetime.now(UTC)
    f = filters or SearchFilters()
    if check_out <= check_in:
        raise _bad("check-out comes after check-in", "bad_dates", "check_out")
    if (check_out - check_in).days > MAX_NIGHTS:
        raise _bad(f"a stay lasts {MAX_NIGHTS} nights at most here", "too_long", "check_out")
    w, s2, e2, n = f.bbox if f.bbox else (None, None, None, None)
    nights = pricing.nights_between(check_in, check_out)
    async with db.read_only() as conn:
        cands = await db.fetch_all(conn, CANDIDATES_SQL, {
            "cc": ctx.country, "loc": location, "w": w, "s2": s2, "e2": e2, "n": n, "instant": f.instant,
            "payprop": f.pay_at_property, "stars": f.stars, "amen": f.amenities})
        cands = [c for c in cands if not f.types or (c["ptype"] or "apartment") in f.types or (not c["ptype"] and "apartment" in f.types)]
        ids = [c["listing_id"] for c in cands]
        listings = {i: await _listing(conn, i) for i in ids}
        props = {i: await _property(conn, listings[i]) for i in ids}
        if f.types:
            ids = [i for i in ids if props[i]["property_type"] in f.types]
        room_rows = await db.fetch_all(conn, """
            SELECT * FROM booking.stay_room_types WHERE listing_id = ANY(:ids) AND active ORDER BY sort_order""",
            {"ids": ids})
        by_listing: dict[uuid.UUID, list[dict[str, Any]]] = {}
        for r in room_rows:
            by_listing.setdefault(r["listing_id"], []).append(dict(r))
        all_rooms = [r["id"] for r in room_rows]
        rates = await _rates(conn, all_rooms, check_in, check_out)
        held = await _held(conn, all_rooms, check_in, check_out)
        reviews = await _review_summary(conn, ids)
        found = []
        for c in cands:
            lid = c["listing_id"]
            if lid not in props:
                continue
            prop, listing = props[lid], listings[lid]
            try:
                _check_window(prop, listing, check_in, check_out, now)
            except ValidationFailed:
                continue
            best = None
            for room in by_listing.get(lid, []):
                if _free(room, nights, held[room["id"]]) < rooms:
                    continue
                offer = _offers(room, prop, listing, check_in=check_in, check_out=check_out, adults=adults,
                                children=children, rooms=rooms, rates=rates[room["id"]], free=rooms)
                for o in offer["offers"]:
                    if f.free_cancellation and not o["free_until"]:
                        continue
                    if f.breakfast and not o["breakfast_included"]:
                        continue
                    if best is None or o["total"] < best[1]["total"]:
                        best = (room, o, _free(room, nights, held[room["id"]]))
            if best is None:
                continue
            room, o, left = best
            if f.price_max is not None and o["total"] > f.price_max:
                continue
            rv = reviews.get(lid)
            if f.score_min is not None and (rv is None or (rv["score"] or 0) < f.score_min):
                continue
            found.append((c, prop, room, o, left, rv))
        key = {
            "recommended": lambda x: (-(x[0]["promotion_level"] or 0), -((x[5] or {}).get("score") or 0),
                                      -(float(x[0]["quality_score"] or 0)), x[3]["total"]),
            "price_asc": lambda x: (x[3]["total"],),
            "price_desc": lambda x: (-x[3]["total"],),
            "score": lambda x: (-((x[5] or {}).get("score") or 0), -((x[5] or {}).get("count") or 0), x[3]["total"]),
            "stars": lambda x: (-(x[1]["stars"] or 0), x[3]["total"]),
        }[f.sort]
        found.sort(key=key)
        totals = [x[3]["total"] for x in found]
        page = found[offset:offset + limit]
        items = []
        for c, prop, room, o, left, rv in page:
            items.append({**_card(settings, c), "id": c["listing_id"],
                          "stay": {"type": prop["property_type"], "stars": prop["stars"], "nights": len(nights),
                                   "total": o["total"], "per_night": o["per_night"], "currency": c["price_currency"],
                                   "room": {"id": room["id"], "name": room["name"], "kind": room["kind"]},
                                   "rate_plan": o["rate_plan"], "free_until": o["free_until"],
                                   "breakfast_included": o["breakfast_included"], "city_tax": o["city_tax"],
                                   "rooms_left": left if left <= 5 else None, "instant": bool(prop["instant_book"]),
                                   "pay_at_property": "cash" in prop["payment_methods"],
                                   "amenities": prop["amenities"][:8],
                                   "reviews": rv}})
    return {"items": items, "total": len(found), "has_more": offset + limit < len(found), "nights": len(nights),
            "price_range": {"min": min(totals), "max": max(totals)} if totals else None}


# --- the clock ------------------------------------------------------------------------------------------------------

async def tick(conn: AsyncConnection, now: datetime | None = None) -> int:
    """Lapse unanswered requests and unpaid holds, remind guests and properties the day before check-in, close stays
    whose check-out passed (their payout or fee falls due), and publish reviews whose window closed."""
    now = now or datetime.now(UTC)
    n = 0
    lapsed = await db.fetch_all(conn, """
        UPDATE booking.stay_reservations SET status = 'expired', respond_by = NULL, closed_reason = 'no_answer'
         WHERE status = 'requested' AND respond_by <= :now RETURNING id""", {"now": now})
    unpaid = await db.fetch_all(conn, """
        UPDATE booking.stay_reservations SET status = 'expired', closed_reason = 'not_paid', payment_by = NULL
         WHERE status = 'awaiting_payment' AND payment_by <= :now RETURNING id""", {"now": now})
    for row in [*lapsed, *unpaid]:
        r = await _res(conn, row["id"])
        await _notify(conn, [r["guest_account_id"]], "stay_expired", r)
        await _ledger(conn, row["id"], now)
    n += len(lapsed) + len(unpaid)

    soon = await db.fetch_all(conn, """
        SELECT r.id FROM booking.stay_reservations r
          JOIN listing.listings l ON l.id = r.listing_id
          LEFT JOIN booking.stay_properties p ON p.listing_id = r.listing_id
          LEFT JOIN geo.countries co ON co.code = l.country_code
         WHERE r.status = 'confirmed' AND r.reminder_at IS NULL
           AND (lower(r.stay) + coalesce(p.check_in_from, time '14:00')) AT TIME ZONE coalesce(co.timezone, 'UTC')
               BETWEEN CAST(:now AS timestamptz) AND CAST(:now AS timestamptz) + interval '30 hours'""", {"now": now})
    for row in soon:
        await db.execute(conn, "UPDATE booking.stay_reservations SET reminder_at = :now WHERE id = :id",
                         {"id": row["id"], "now": now})
        r = await _res(conn, row["id"])
        await _notify(conn, [r["guest_account_id"]], "stay_reminder", r, email=True)
        await _notify(conn, _hosts(_listing_of(r)), "stay_arriving", r)
    n += len(soon)

    # A day after check-out: a stay nobody closed is complete (checked in or not recorded), so its money falls due.
    done = await db.fetch_all(conn, """
        UPDATE booking.stay_reservations r SET status = 'completed',
               closed_reason = CASE WHEN r.status = 'confirmed' THEN 'not_recorded' ELSE r.closed_reason END
          FROM listing.listings l
          LEFT JOIN geo.countries co ON co.code = l.country_code
         WHERE l.id = r.listing_id AND r.status IN ('confirmed', 'checked_in')
           AND (upper(r.stay) + time '23:59') AT TIME ZONE coalesce(co.timezone, 'UTC') <= :now
        RETURNING r.id""", {"now": now})
    for row in done:
        r = await _res(conn, row["id"])
        await _notify(conn, [r["guest_account_id"]], "stay_review", r)
        await _ledger(conn, row["id"], now)
    n += len(done)

    ripe = await db.fetch_all(conn, """
        SELECT id FROM reputation.reviews WHERE stay_reservation_id IS NOT NULL AND status = 'pending'
           AND publish_after <= :now""", {"now": now})
    if ripe:
        n += await _publish_reviews(conn, [r["id"] for r in ripe])
    return n
