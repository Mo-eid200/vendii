"""The pure rules behind renting: modes, prices, stay lengths, the owner's terms, busy days, the calendar feed."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from tests.harness import pgsession

pgsession.install_stubs()

from vendii.modules.listing import rentals as r  # noqa: E402


def test_modes_follow_the_kind_of_rent() -> None:
    assert r.allowed_modes("rent_short") == ("daily", "monthly")
    assert r.allowed_modes("rent_long") == ("monthly", "yearly")
    assert r.allowed_modes("sale") == ()
    assert r.default_mode("rent_short", "night") == "daily"
    assert r.default_mode("rent_short", "month") == "monthly"
    assert r.default_mode("rent_long", "month") == "yearly"
    assert r.default_mode("sale", None) is None


def test_prices_per_night_and_month() -> None:
    assert r.nightly_price(5000, "night") == 5000
    assert r.nightly_price(7000, "week") == 1000
    assert r.nightly_price(30000, "month") is None  # a monthly price says nothing fair about one night
    assert r.monthly_price(60000, "month") == 60000
    assert r.monthly_price(1200000, "year") == 100000
    assert r.monthly_price(None, "month") is None
    assert r.estimate("daily", 5000, "night", 3, 2000) == 17000
    assert r.estimate("monthly", 60000, "month", 3, 2000) == 180000  # no cleaning fee on a monthly stay
    assert r.estimate("daily", 30000, "month", 3, None) is None


def test_months_end_on_the_same_day_or_the_last_one() -> None:
    assert r.add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert r.add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert r.add_months(date(2026, 11, 15), 3) == date(2027, 2, 15)
    assert r.stay_end("monthly", date(2027, 3, 1), end=None, months=2) == (date(2027, 5, 1), 2)
    assert r.stay_end("daily", date(2027, 3, 1), end=date(2027, 3, 4), months=None) == (date(2027, 3, 4), 3)
    with pytest.raises(ValueError):
        r.stay_end("daily", date(2027, 3, 1), end=date(2027, 3, 1), months=None)
    with pytest.raises(ValueError):
        r.stay_end("monthly", date(2027, 3, 1), end=None, months=None)


def test_owner_terms() -> None:
    terms = {"notice_days": 2, "horizon_days": 90, "min_stay": 2, "max_stay": 10}
    today = date(2027, 1, 1)
    r.check_stay(terms, date(2027, 1, 3), 2, today)
    for start, units, code in ((date(2027, 1, 2), 2, "too_soon"), (date(2027, 6, 1), 2, "too_far"),
                               (date(2027, 1, 5), 1, "too_short"), (date(2027, 1, 5), 11, "too_long")):
        with pytest.raises(ValueError) as e:
            r.check_stay(terms, start, units, today)
        assert str(e.value) == code


def test_busy_days_merge() -> None:
    d = date
    assert r.merge([(d(2027, 1, 5), d(2027, 1, 8)), (d(2027, 1, 1), d(2027, 1, 3)), (d(2027, 1, 8), d(2027, 1, 9))]) == [
        (d(2027, 1, 1), d(2027, 1, 3)), (d(2027, 1, 5), d(2027, 1, 9))]


def test_codes_and_calendar_feed() -> None:
    code = r.new_code("B")
    assert len(code) == 8 and code[0] == "B" and set(code[1:]) <= set(r.CODE_ALPHABET)
    ics = r.ical_calendar("VENDII A1; test", [("x@vendii", date(2027, 1, 5), date(2027, 1, 8), "Booked on VENDII")],
                          datetime(2027, 1, 1, 12, tzinfo=UTC))
    assert ics.startswith("BEGIN:VCALENDAR\r\n") and ics.endswith("END:VCALENDAR\r\n")
    assert "DTSTART;VALUE=DATE:20270105" in ics and "DTEND;VALUE=DATE:20270108" in ics
    assert "X-WR-CALNAME:VENDII A1\\; test" in ics


def test_input_rules() -> None:
    with pytest.raises(ValueError):
        r.TermsIn(mode="daily", min_stay=5, max_stay=2)
    with pytest.raises(ValueError):
        r.TermsIn(mode="yearly", documents=["passport"])
    assert r.TermsIn(mode="yearly", documents=["income", "id", "id"]).documents == ["id", "income"]
    with pytest.raises(ValueError):
        r.ApplicationIn(move_in=date(2027, 1, 1), term_months=12, monthly_income=1000)
