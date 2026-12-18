"""Mediation's pure rules: which listings it is for, which fee applies, where a case can move."""

from __future__ import annotations

from vendii.modules.listing import mediation as md

SALE_BANDS = [
    {"id": 1, "min_price": None, "max_price": 10_000_000, "fee_amount": 50_000},
    {"id": 2, "min_price": 10_000_000, "max_price": 30_000_000, "fee_amount": 100_000},
    {"id": 3, "min_price": 30_000_000, "max_price": None, "fee_amount": 200_000},
]


def test_kind_is_sale_or_yearly_rent_only() -> None:
    assert md.kind_of("sale") == "sale" and md.kind_of("rent_long") == "rent"
    assert md.kind_of("rent_short") is None and md.kind_of("job") is None and md.kind_of(None) is None


def test_bands_include_the_lower_edge_and_exclude_the_upper() -> None:
    assert md.pick_rule(SALE_BANDS, 0)["id"] == 1
    assert md.pick_rule(SALE_BANDS, 9_999_999)["id"] == 1
    assert md.pick_rule(SALE_BANDS, 10_000_000)["id"] == 2
    assert md.pick_rule(SALE_BANDS, 30_000_000)["id"] == 3
    assert md.pick_rule(SALE_BANDS, 10**12)["id"] == 3


def test_gaps_and_missing_price() -> None:
    gap = [{"id": 1, "min_price": 5, "max_price": 10, "fee_amount": 1}]
    assert md.pick_rule(gap, 4) is None and md.pick_rule(gap, 10) is None
    assert md.pick_rule(SALE_BANDS, None) is None  # a banded fee needs a price
    fixed = [{"id": 9, "min_price": None, "max_price": None, "fee_amount": 30_000}]
    assert md.pick_rule(fixed, None)["id"] == 9 and md.pick_rule(fixed, 123)["id"] == 9
    assert md.pick_rule([], 100) is None


def test_steps_and_codes() -> None:
    assert md.next_steps("documents") == ["terms", "contract", "handover"]
    assert md.next_steps("handover") == ["documents", "terms", "contract"]
    for _ in range(50):
        c = md.new_code()
        assert len(c) == 8 and c[0] == "M" and set(c[1:]) <= set(md.CODE_ALPHABET)


def test_fee_for_fixed_and_percentage() -> None:
    from decimal import Decimal

    assert md.fee_for(15_000_000, fixed=50_000, percent=None) == 50_000
    assert md.fee_for(None, fixed=50_000, percent=None) == 50_000
    assert md.fee_for(15_000_000, fixed=None, percent=Decimal("2.5")) == 375_000
    assert md.fee_for(1_001, fixed=None, percent=Decimal("2.5")) == 25  # 25.025 rounds to 25
    assert md.fee_for(1_002, fixed=None, percent=Decimal("2.5")) == 25  # 25.05 rounds to 25
    assert md.fee_for(1_020, fixed=None, percent=Decimal("2.5")) == 26  # 25.5 rounds half up
    assert md.fee_for(None, fixed=None, percent=Decimal("2.5")) is None
    assert md.fee_for(1_000_000, fixed=None, percent=Decimal("1"), floor=20_000) == 20_000
    assert md.fee_for(100_000_000, fixed=None, percent=Decimal("3"), cap=1_000_000) == 1_000_000
