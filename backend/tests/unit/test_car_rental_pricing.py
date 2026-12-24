"""Car rentals: the pure rules (days, price, refunds, late fees, km, fleet availability, fleet stats)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from vendii.modules.carrental import pricing
from vendii.modules.carrental.service import fleet_stats, full_ranges

T0 = datetime(2027, 3, 1, 10, 0, tzinfo=UTC)


def test_days_are_started_24_hour_periods():
    assert pricing.rental_days(T0, T0 + timedelta(hours=24)) == 1
    assert pricing.rental_days(T0, T0 + timedelta(hours=25)) == 2
    assert pricing.rental_days(T0, T0 + timedelta(hours=3)) == 1
    with pytest.raises(ValueError):
        pricing.rental_days(T0, T0)


def test_daily_rate_from_the_listing_period():
    assert pricing.daily_rate(4000, "day") == 4000
    assert pricing.daily_rate(70000, "week") == 10000
    assert pricing.daily_rate(90000, "month") == 3000
    assert pricing.daily_rate(None, "day") is None


TERMS = {"weekly_discount_pct": 10, "monthly_discount_pct": 25, "driver_price_day": 3000, "delivery_fee": 1500,
         "one_way_fee": 5000, "deposit_amount": 30000, "km_per_day": 200,
         "extras": [{"key": "child_seat", "name": "Child seat", "price": 500, "per": "day"},
                    {"key": "gps", "name": "GPS", "price": 1000, "per": "trip"}, {"bad": True}]}


def test_quote_adds_every_part():
    q = pricing.quote(daily=4000, days=3, terms=TERMS, with_driver=True, delivery=True, collection=True,
                      one_way=True, extras=["child_seat", "gps", "unknown"])
    assert (q.base, q.discount, q.driver, q.delivery, q.one_way) == (12000, 0, 9000, 3000, 5000)
    assert [x["amount"] for x in q.extras] == [1500, 1000]
    assert q.total == 12000 + 9000 + 3000 + 5000 + 2500
    assert q.deposit == 30000 and q.km_included == 600


def test_weekly_and_monthly_discounts():
    assert pricing.quote(daily=4000, days=7, terms=TERMS).discount == 2800       # 10 % of 28,000
    month = pricing.quote(daily=4000, days=30, terms=TERMS)
    assert month.discount_pct == 25 and month.total == 120000 - 30000
    assert pricing.quote(daily=4000, days=6, terms=TERMS).discount == 0


def test_refund_by_policy_and_who_cancels():
    pickup = T0 + timedelta(days=10)
    assert pricing.refund("flexible", 10000, pickup - timedelta(hours=30), pickup) == 10000
    assert pricing.refund("flexible", 10000, pickup - timedelta(hours=2), pickup) == 5000
    assert pricing.refund("moderate", 10000, pickup - timedelta(days=6), pickup) == 10000
    assert pricing.refund("moderate", 10000, pickup - timedelta(days=2), pickup) == 5000
    assert pricing.refund("moderate", 10000, pickup - timedelta(hours=3), pickup) == 0
    assert pricing.refund("strict", 10000, pickup - timedelta(days=8), pickup) == 5000
    assert pricing.refund("strict", 10000, pickup - timedelta(days=1), pickup) == 0
    assert pricing.refund("strict", 10000, pickup - timedelta(hours=1), pickup, by="host") == 10000
    assert pricing.refund("moderate", 0, T0, pickup) == 0


def test_late_fee_and_extra_km():
    due = T0
    assert pricing.late_fee(due, due + timedelta(minutes=50), per_hour=1000, daily=4000) == 0
    assert pricing.late_fee(due, due + timedelta(minutes=61), per_hour=1000, daily=4000) == 2000
    assert pricing.late_fee(due, due + timedelta(hours=5), per_hour=None, daily=4000) == 4000
    assert pricing.extra_km(750, 600, 20) == 3000
    assert pricing.extra_km(500, 600, 20) == 0
    assert pricing.extra_km(900, None, 20) == 0
    assert pricing.platform_fee(10000, 10) == 1000 and pricing.platform_fee(10000, 80) == 5000


def test_full_ranges_merge_times_when_every_car_is_out():
    h = lambda n: T0 + timedelta(hours=n)  # noqa: E731
    rows = [(1, h(0), h(10)), (2, h(5), h(20)), (0, h(30), h(40))]
    assert full_ranges(rows, 2) == [(h(5), h(10)), (h(30), h(40))]
    assert full_ranges(rows, 1) == [(h(0), h(20)), (h(30), h(40))]
    assert full_ranges([], 3) == []


def test_fleet_stats_prorates_revenue_and_counts_occupancy():
    start, end = T0, T0 + timedelta(days=10)
    cars = [{"fleet": 2, "rentals": [
        {"status": "confirmed", "start": T0 + timedelta(days=8), "end": T0 + timedelta(days=12), "total": 40000,
         "currency": "EUR"},
        {"status": "completed", "start": T0, "end": T0 + timedelta(days=5), "total": 20000, "currency": "EUR"},
        {"status": "requested", "start": T0, "end": T0 + timedelta(days=1), "total": 1, "currency": "EUR"}]}]
    s = fleet_stats(cars, start, end)
    assert s["revenue"] == {"EUR": 20000 + 20000}
    assert s["occupancy_pct"] == round(100 * 7 / 20)
    assert s["requests"] == 1 and s["cars"] == 2


def test_point_fees_add_to_the_total() -> None:
    q = pricing.quote(daily=4000, days=2, terms={}, point_fees=3000)
    assert q.points == 3000 and q.total == 8000 + 3000 and q.as_dict()["points"] == 3000
    assert pricing.quote(daily=4000, days=2, terms={}, point_fees=-5).total == 8000
