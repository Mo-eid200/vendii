"""Pure rules of Stays: nightly prices, the price of a stay, free rooms per night and refunds. No I/O.

Amounts are minor units of the property's currency. Every function is deterministic, so the price a guest sees
before booking is the price the reservation stores.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

WEEK_NIGHTS, MONTH_NIGHTS = 7, 28              # from here the weekly / monthly discount applies
WEEKEND = (4, 5)                               # Friday and Saturday nights

# Days before check-in (at the property's check-in time) up to which a guest gets a full refund, and the share
# refunded after that. Flexible: free until a day before, then the first night is kept. Moderate: free until 5
# days before, then half. Strict: half back until 14 days before, then nothing. The non-refundable rate: nothing.
POLICIES: dict[str, dict[str, Any]] = {
    "flexible": {"free_days": 1, "late": "first_night"},
    "moderate": {"free_days": 5, "late": 50},
    "strict": {"free_days": None, "half_days": 14, "late": 0},
}


class StayError(ValueError):
    """A stay that can't be booked as asked; `code` says why and `value` carries the limit when there is one."""

    def __init__(self, code: str, value: int | None = None):
        super().__init__(code)
        self.code = code
        self.value = value


def nights_between(check_in: date, check_out: date) -> list[date]:
    if check_out <= check_in:
        raise StayError("bad_dates")
    return [check_in + timedelta(days=i) for i in range((check_out - check_in).days)]


@dataclass(frozen=True)
class Rate:
    """A seasonal rule for one night: price, minimum stay when arriving that day, closed to sale or to arrival."""
    price: int | None = None
    min_nights: int | None = None
    closed: bool = False
    closed_to_arrival: bool = False


def night_price(room: dict[str, Any], night: date, rate: Rate | None) -> int:
    if rate is not None and rate.price is not None:
        return int(rate.price)
    if room.get("weekend_price") is not None and night.weekday() in WEEKEND:
        return int(room["weekend_price"])
    return int(room["base_price"])


def free_rooms(inventory: int, nights: list[date], held: list[tuple[date, date, int]]) -> dict[date, int]:
    """Rooms of a type still free each night, given the rooms held by reservations and blocks ([start, end) days)."""
    out = {n: inventory for n in nights}
    for start, end, rooms in held:
        for n in nights:
            if start <= n < end:
                out[n] -= rooms
    return {n: max(0, v) for n, v in out.items()}


@dataclass
class StayQuote:
    nights: int
    rooms: int
    adults: int
    children: int
    nightly: list[dict[str, Any]]
    room_total: int
    extra_guests: int
    children_fee: int
    breakfast: int
    breakfast_included: bool
    discount: int
    discount_pct: int
    discount_kind: str | None
    nonref_discount: int
    cleaning: int
    total: int
    city_tax: int
    rate_plan: str
    free_until: datetime | None = None
    deposit: int = 0
    lines: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"nights": self.nights, "rooms": self.rooms, "adults": self.adults, "children": self.children,
                "nightly": [{"date": x["date"].isoformat(), "price": x["price"]} for x in self.nightly],
                "room_total": self.room_total, "extra_guests": self.extra_guests, "children_fee": self.children_fee,
                "breakfast": self.breakfast, "breakfast_included": self.breakfast_included, "discount": self.discount,
                "discount_pct": self.discount_pct, "discount_kind": self.discount_kind,
                "nonref_discount": self.nonref_discount, "cleaning": self.cleaning, "total": self.total,
                "city_tax": self.city_tax, "rate_plan": self.rate_plan,
                "free_until": self.free_until.isoformat() if self.free_until else None, "deposit": self.deposit}


def check_guests(room: dict[str, Any], prop: dict[str, Any], *, adults: int, children: int, rooms: int) -> None:
    if adults < 1 or rooms < 1 or children < 0:
        raise StayError("bad_guests")
    if adults < rooms:
        raise StayError("adult_per_room")
    if children and not prop.get("children_allowed", True):
        raise StayError("no_children")
    if math.ceil(adults / rooms) > int(room["max_adults"]):
        raise StayError("too_many_adults", int(room["max_adults"]))
    if math.ceil(children / rooms) > int(room.get("max_children") or 0):
        raise StayError("too_many_children", int(room.get("max_children") or 0))


def quote(*, room: dict[str, Any], prop: dict[str, Any], check_in: date, check_out: date, adults: int,
          children: int = 0, rooms: int = 1, rate_plan: str = "standard", breakfast: bool = False,
          rates: dict[date, Rate] | None = None, check_in_at: datetime | None = None) -> StayQuote:
    """The price of a stay in `rooms` rooms of one room type. Raises StayError when the stay breaks a rule.

    `check_in_at` is the check-in moment at the property (its time zone); it sets until when cancelling is free."""
    rates = rates or {}
    nights = nights_between(check_in, check_out)
    n = len(nights)
    check_guests(room, prop, adults=adults, children=children, rooms=rooms)
    arrival = rates.get(check_in)
    min_n = int(arrival.min_nights if arrival and arrival.min_nights else room.get("min_nights") or 1)
    if n < min_n:
        raise StayError("min_nights", min_n)
    if room.get("max_nights") and n > int(room["max_nights"]):
        raise StayError("max_nights", int(room["max_nights"]))
    if arrival and arrival.closed_to_arrival:
        raise StayError("closed_to_arrival")
    if any(rates[d].closed for d in nights if d in rates):
        raise StayError("closed")
    if rate_plan == "non_refundable" and not room.get("nonref_discount_pct"):
        raise StayError("no_nonrefundable")
    if rate_plan not in ("standard", "non_refundable"):
        raise StayError("bad_rate_plan")
    if breakfast and room.get("breakfast") != "optional":
        raise StayError("no_breakfast")

    prices = [night_price(room, d, rates.get(d)) for d in nights]
    nightly: list[dict[str, Any]] = [{"date": d, "price": p} for d, p in zip(nights, prices, strict=True)]
    room_total = sum(prices) * rooms
    over = max(0, adults - int(room.get("included_guests") or 1) * rooms)
    extra_guests = over * int(room.get("extra_guest_fee") or 0) * n
    children_fee = children * int(room.get("child_fee") or 0) * n
    base = room_total + extra_guests + children_fee
    pct, kind = 0, None
    if n >= MONTH_NIGHTS and prop.get("monthly_discount_pct"):
        pct, kind = int(prop["monthly_discount_pct"]), "monthly"
    elif n >= WEEK_NIGHTS and prop.get("weekly_discount_pct"):
        pct, kind = int(prop["weekly_discount_pct"]), "weekly"
    discount = round(base * pct / 100)
    nonref = round((base - discount) * int(room["nonref_discount_pct"]) / 100) if rate_plan == "non_refundable" else 0
    included = room.get("breakfast") == "included"
    bf = int(room.get("breakfast_price") or 0) * (adults + children) * n if breakfast else 0
    cleaning = int(prop.get("cleaning_fee") or 0) * rooms
    total = max(0, base - discount - nonref + bf + cleaning)
    tax = int(prop.get("city_tax") or 0)
    basis = prop.get("city_tax_basis") or "person_night"
    city_tax = tax * adults * n if basis == "person_night" else tax * rooms * n if basis == "room_night" else tax * rooms
    free_until = None
    if check_in_at is not None and rate_plan == "standard":
        days = POLICIES.get(prop.get("cancellation") or "moderate", POLICIES["moderate"]).get("free_days")
        free_until = check_in_at - timedelta(days=days) if days else None
    return StayQuote(nights=n, rooms=rooms, adults=adults, children=children, nightly=nightly, room_total=room_total,
                     extra_guests=extra_guests, children_fee=children_fee, breakfast=bf, breakfast_included=included,
                     discount=discount, discount_pct=pct, discount_kind=kind, nonref_discount=nonref, cleaning=cleaning,
                     total=total, city_tax=city_tax, rate_plan=rate_plan, free_until=free_until,
                     deposit=int(prop.get("deposit_amount") or 0))


def platform_fee(amount: int, pct: float) -> int:
    return max(0, round(amount * max(0.0, min(pct, 50.0)) / 100))


def refund(*, policy: str, rate_plan: str, paid: int, nights: int, now: datetime, check_in_at: datetime,
           by: str = "guest") -> int:
    """What goes back to the guest when a reservation is cancelled. The property (or VENDII) cancelling refunds all."""
    if paid <= 0:
        return 0
    if by != "guest":
        return paid
    if rate_plan == "non_refundable":
        return 0
    rule = POLICIES.get(policy, POLICIES["moderate"])
    ahead = check_in_at - now
    if rule.get("free_days") and ahead >= timedelta(days=rule["free_days"]):
        return paid
    if rule.get("half_days") and ahead >= timedelta(days=rule["half_days"]):
        return round(paid / 2)
    late = rule["late"]
    if late == "first_night":
        return max(0, paid - math.ceil(paid / max(1, nights)))
    return round(paid * int(late) / 100)
