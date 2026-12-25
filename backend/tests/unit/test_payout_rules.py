"""The bookings ledger's pure rules: gateway fee, working days, card and cash entries."""

from __future__ import annotations

from datetime import date

from vendii.modules.payouts import rules


def test_gateway_fee() -> None:
    assert rules.gateway_fee(8000, 290, 30) == 262
    assert rules.gateway_fee(0, 290, 30) == 0
    assert rules.gateway_fee(1000, 0, 0) == 0


def test_business_days_skip_weekends() -> None:
    fri = date(2027, 1, 15)
    assert rules.add_business_days(fri, 1) == date(2027, 1, 18)       # Monday
    assert rules.add_business_days(fri, 10) == date(2027, 1, 29)
    assert rules.add_business_days(date(2027, 1, 16), 1) == date(2027, 1, 18)   # from a Saturday
    assert rules.add_business_days(fri, 0) == fri


def test_card_and_cash_entries() -> None:
    held = rules.card_entry(booked=8000, refunded=0, platform_fee=800, bps=290, fixed=30, over=False)
    assert (held.status, held.net) == ("held", 6938)
    part = rules.card_entry(booked=8000, refunded=4000, platform_fee=400, bps=290, fixed=30, over=True)
    assert (part.status, part.gross, part.gateway_fee, part.net) == ("due", 4000, 262, 3338)
    full = rules.card_entry(booked=8000, refunded=8000, platform_fee=0, bps=290, fixed=30, over=True)
    assert (full.status, full.net, full.gateway_fee) == ("cancelled", 0, 0)
    cash = rules.cash_entry(booked=4000, platform_fee=400, over=True)
    assert (cash.status, cash.gross, cash.net) == ("owed", 4000, -400)
