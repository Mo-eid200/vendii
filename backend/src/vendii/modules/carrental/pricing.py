"""Pure rules of car rentals: how many days, the price, refunds, late fees and extra kilometres. No I/O.

Amounts are minor units of the listing's currency (cents). Every function is deterministic so the price a renter
sees before booking is the price the booking stores.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
LATE_GRACE = timedelta(minutes=59)          # a car back within the hour is not late
WEEK_DAYS, MONTH_DAYS = 7, 28               # from here the weekly / monthly discount applies
CANCELLATION: dict[str, tuple[tuple[timedelta, int], ...]] = {
    # (at least this long before pick-up, percent refunded), most generous first; later than all of them: 0 %
    "flexible": ((DAY, 100), (timedelta(0), 50)),
    "moderate": ((timedelta(days=5), 100), (DAY, 50)),
    "strict": ((timedelta(days=7), 50),),
}


def rental_days(start: datetime, end: datetime) -> int:
    """Started 24-hour periods: 10:00 to 10:00 the next day is 1 day, to 11:30 is 2 (an hour's grace is not given
    here; late returns are handled by the late fee)."""
    if end <= start:
        raise ValueError("bad_period")
    return max(1, math.ceil((end - start) / DAY))


def daily_rate(amount: int | None, period: str | None) -> int | None:
    """One day's price from the listing's price and its period."""
    if amount is None or amount < 0:
        return None
    if period in (None, "day", "once"):
        return amount
    if period == "hour":
        return amount * 24
    if period == "week":
        return round(amount / 7)
    if period == "month":
        return round(amount / 30)
    if period == "year":
        return round(amount / 365)
    return amount


@dataclass(frozen=True)
class Extra:
    key: str
    name: str
    price: int
    per: str = "day"          # "day" or "trip"


def parse_extras(raw: Any) -> list[Extra]:
    out: list[Extra] = []
    for x in raw or []:
        if not isinstance(x, dict):
            continue
        try:
            price = int(x.get("price") or 0)
        except (TypeError, ValueError):
            continue
        key, name = str(x.get("key") or "").strip(), str(x.get("name") or "").strip()
        if key and name and price >= 0:
            out.append(Extra(key[:40], name[:80], price, "trip" if x.get("per") == "trip" else "day"))
    return out


@dataclass
class Quote:
    days: int
    daily: int
    base: int
    discount: int
    discount_pct: int
    driver: int
    delivery: int
    one_way: int
    extras: list[dict[str, Any]] = field(default_factory=list)
    points: int = 0                     # airport, station or other point fees for the pick-up and the return
    total: int = 0
    deposit: int = 0
    km_included: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"days": self.days, "daily": self.daily, "base": self.base, "discount": self.discount,
                "discount_pct": self.discount_pct, "driver": self.driver, "delivery": self.delivery,
                "one_way": self.one_way, "points": self.points, "extras": self.extras, "total": self.total, "deposit": self.deposit,
                "km_included": self.km_included}


def quote(*, daily: int, days: int, terms: dict[str, Any], with_driver: bool = False, delivery: bool = False,
          collection: bool = False, one_way: bool = False, extras: list[str] | None = None,
          point_fees: int = 0) -> Quote:
    """The price of one rental. `delivery`: the car is brought to the renter's address; `collection`: picked up
    from an address at the end; `one_way`: returned to another point than where it was picked up."""
    base = daily * days
    pct = 0
    if days >= MONTH_DAYS and terms.get("monthly_discount_pct"):
        pct = int(terms["monthly_discount_pct"])
    elif days >= WEEK_DAYS and terms.get("weekly_discount_pct"):
        pct = int(terms["weekly_discount_pct"])
    discount = round(base * pct / 100)
    driver = (int(terms.get("driver_price_day") or 0) * days) if with_driver else 0
    fee = terms.get("delivery_fee")
    deliveries = (1 if delivery else 0) + (1 if collection else 0)
    delivery_total = int(fee or 0) * deliveries
    one_way_total = int(terms.get("one_way_fee") or 0) if one_way else 0
    chosen = set(extras or [])
    lines: list[dict[str, Any]] = []
    extras_total = 0
    for x in parse_extras(terms.get("extras")):
        if x.key in chosen:
            amount = x.price * (days if x.per == "day" else 1)
            extras_total += amount
            lines.append({"key": x.key, "name": x.name, "per": x.per, "price": x.price, "amount": amount})
    total = base - discount + driver + delivery_total + one_way_total + extras_total + max(0, point_fees)
    km = terms.get("km_per_day")
    return Quote(days=days, daily=daily, base=base, discount=discount, discount_pct=pct, driver=driver,
                 delivery=delivery_total, one_way=one_way_total, extras=lines, points=max(0, point_fees),
                 total=max(0, total),
                 deposit=int(terms.get("deposit_amount") or 0), km_included=int(km) * days if km else None)


def platform_fee(total: int, pct: float) -> int:
    return max(0, round(total * max(0.0, min(pct, 50.0)) / 100))


def refund(policy: str, paid: int, now: datetime, pickup: datetime, *, by: str = "renter") -> int:
    """What goes back to the renter when a booking is cancelled. The host (or VENDII) cancelling refunds all."""
    if paid <= 0:
        return 0
    if by != "renter":
        return paid
    ahead = pickup - now
    for before, pct in CANCELLATION.get(policy, CANCELLATION["moderate"]):
        if ahead >= before:
            return round(paid * pct / 100)
    return 0


def late_fee(due: datetime, returned: datetime, *, per_hour: int | None, daily: int) -> int:
    """Late return: the hourly late fee for each started hour past the grace, or a day's price for each started
    day when the owner set no hourly fee."""
    late = returned - due
    if late <= LATE_GRACE:
        return 0
    if per_hour:
        return per_hour * math.ceil(late / HOUR)
    return daily * math.ceil(late / DAY)


def extra_km(driven: int | None, included: int | None, fee: int | None) -> int:
    if driven is None or included is None or not fee:
        return 0
    return max(0, driven - included) * fee
