"""Stays' pure rules: nightly prices, weekend and seasonal prices, guests, discounts, refunds, free rooms."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from vendii.modules.stays import pricing
from vendii.modules.stays.pricing import Rate, StayError

ROOM = {"base_price": 10000, "weekend_price": 13000, "max_adults": 2, "max_children": 1, "included_guests": 2,
        "extra_guest_fee": 2000, "child_fee": 1000, "min_nights": 2, "max_nights": 30, "nonref_discount_pct": 10,
        "breakfast": "optional", "breakfast_price": 800, "inventory": 5}
PROP = {"children_allowed": True, "weekly_discount_pct": 10, "monthly_discount_pct": 25, "cleaning_fee": 3000,
        "city_tax": 100, "city_tax_basis": "person_night", "cancellation": "moderate", "deposit_amount": 20000}
MON = date(2027, 3, 1)          # a Monday


def test_nights_and_weekend_prices() -> None:
    q = pricing.quote(room=ROOM, prop=PROP, check_in=MON + timedelta(days=3), check_out=MON + timedelta(days=6), adults=2)
    # Thursday 10000, Friday 13000, Saturday 13000; one room's cleaning; city tax 2 adults × 3 nights × 1.00
    assert [n["price"] for n in q.nightly] == [10000, 13000, 13000]
    assert (q.nights, q.room_total, q.cleaning, q.total, q.city_tax) == (3, 36000, 3000, 39000, 600)


def test_seasonal_rules_min_stay_and_closed() -> None:
    rates = {MON: Rate(price=20000, min_nights=3), MON + timedelta(days=1): Rate(price=20000)}
    with pytest.raises(StayError) as e:
        pricing.quote(room=ROOM, prop=PROP, check_in=MON, check_out=MON + timedelta(days=2), adults=2, rates=rates)
    assert (e.value.code, e.value.value) == ("min_nights", 3)
    q = pricing.quote(room=ROOM, prop=PROP, check_in=MON, check_out=MON + timedelta(days=3), adults=2, rates=rates)
    assert [n["price"] for n in q.nightly] == [20000, 20000, 10000]
    with pytest.raises(StayError) as e:
        pricing.quote(room=ROOM, prop=PROP, check_in=MON, check_out=MON + timedelta(days=3), adults=2,
                      rates={MON + timedelta(days=1): Rate(closed=True)})
    assert e.value.code == "closed"
    with pytest.raises(StayError) as e:
        pricing.quote(room=ROOM, prop=PROP, check_in=MON, check_out=MON + timedelta(days=3), adults=2,
                      rates={MON: Rate(closed_to_arrival=True)})
    assert e.value.code == "closed_to_arrival"


def test_guests_rooms_breakfast_and_rates() -> None:
    with pytest.raises(StayError) as e:
        pricing.quote(room=ROOM, prop=PROP, check_in=MON, check_out=MON + timedelta(days=2), adults=3)
    assert e.value.code == "too_many_adults"
    # 3 adults in 2 rooms is fine; 2 included per room, so no extra guest fee; a child pays its fee.
    q = pricing.quote(room=ROOM, prop=PROP, check_in=MON, check_out=MON + timedelta(days=2), adults=3, children=1,
                      rooms=2, breakfast=True)
    assert (q.room_total, q.extra_guests, q.children_fee, q.breakfast, q.cleaning) == (40000, 0, 2000, 6400, 6000)
    nonref = pricing.quote(room=ROOM, prop=PROP, check_in=MON, check_out=MON + timedelta(days=2), adults=2,
                           rate_plan="non_refundable")
    assert nonref.nonref_discount == 2000 and nonref.total == 20000 - 2000 + 3000
    with pytest.raises(StayError):
        pricing.quote(room={**ROOM, "breakfast": "none"}, prop=PROP, check_in=MON, check_out=MON + timedelta(days=2),
                      adults=2, breakfast=True)
    with pytest.raises(StayError) as e:
        pricing.quote(room=ROOM, prop={**PROP, "children_allowed": False}, check_in=MON,
                      check_out=MON + timedelta(days=2), adults=2, children=1)
    assert e.value.code == "no_children"


def test_long_stay_discounts() -> None:
    week = pricing.quote(room={**ROOM, "weekend_price": None}, prop=PROP, check_in=MON, check_out=MON + timedelta(days=7),
                         adults=2)
    assert (week.discount_kind, week.discount_pct, week.discount) == ("weekly", 10, 7000)
    month = pricing.quote(room={**ROOM, "weekend_price": None}, prop=PROP, check_in=MON,
                          check_out=MON + timedelta(days=28), adults=2)
    assert (month.discount_kind, month.discount) == ("monthly", 70000)


def test_free_cancellation_and_refunds() -> None:
    at = datetime(2027, 3, 10, 13, 0, tzinfo=UTC)
    q = pricing.quote(room=ROOM, prop=PROP, check_in=date(2027, 3, 10), check_out=date(2027, 3, 12), adults=2,
                      check_in_at=at)
    assert q.free_until == at - timedelta(days=5)
    kw = {"paid": 30000, "nights": 3, "check_in_at": at}
    assert pricing.refund(policy="moderate", rate_plan="standard", now=at - timedelta(days=6), **kw) == 30000
    assert pricing.refund(policy="moderate", rate_plan="standard", now=at - timedelta(days=2), **kw) == 15000
    assert pricing.refund(policy="flexible", rate_plan="standard", now=at - timedelta(hours=3), **kw) == 20000
    assert pricing.refund(policy="strict", rate_plan="standard", now=at - timedelta(days=20), **kw) == 15000
    assert pricing.refund(policy="strict", rate_plan="standard", now=at - timedelta(days=3), **kw) == 0
    assert pricing.refund(policy="flexible", rate_plan="non_refundable", now=at - timedelta(days=30), **kw) == 0
    assert pricing.refund(policy="strict", rate_plan="non_refundable", now=at, by="host", **kw) == 30000


def test_free_rooms_per_night() -> None:
    nights = pricing.nights_between(MON, MON + timedelta(days=3))
    free = pricing.free_rooms(5, nights, [(MON, MON + timedelta(days=2), 2), (MON + timedelta(days=1), MON + timedelta(days=5), 3)])
    assert [free[n] for n in nights] == [3, 0, 2]
