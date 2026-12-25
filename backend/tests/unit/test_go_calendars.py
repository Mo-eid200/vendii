"""VENDII Go calendar feeds: busy nights joined into stretches, car hours in UTC, no guest data in the feed."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from vendii.modules.carrental.service import full_ranges
from vendii.modules.listing.rentals import ical_calendar
from vendii.modules.stays.service import busy_runs


def test_busy_nights_join_into_stretches() -> None:
    nights = [date(2027, 3, 1) + timedelta(days=i) for i in range(10)]
    busy = {date(2027, 3, 2), date(2027, 3, 3), date(2027, 3, 4), date(2027, 3, 8)}
    assert busy_runs(nights, busy) == [(date(2027, 3, 2), date(2027, 3, 5)), (date(2027, 3, 8), date(2027, 3, 9))]
    assert busy_runs(nights, set()) == []


def test_car_feed_uses_exact_utc_times() -> None:
    a = datetime(2027, 3, 1, 9, tzinfo=UTC)
    b = datetime(2027, 3, 3, 18, 30, tzinfo=UTC)
    ics = ical_calendar("VENDII VC-1", [("x@vendii", a, b, "Not available")], datetime(2027, 2, 1, tzinfo=UTC))
    assert "DTSTART:20270301T090000Z" in ics and "DTEND:20270303T183000Z" in ics
    assert "VALUE=DATE" not in ics


def test_fleet_is_busy_only_when_every_car_is_taken() -> None:
    t = lambda h: datetime(2027, 3, 1, h, tzinfo=UTC)  # noqa: E731
    rows = [(1, t(8), t(12)), (2, t(10), t(14))]
    assert full_ranges(rows, 2) == [(t(10), t(12))]
    assert full_ranges(rows, 3) == []
    assert full_ranges([(0, t(1), t(2))], 5) == [(t(1), t(2))]  # a block on every car
