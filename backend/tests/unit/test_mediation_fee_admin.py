"""The dashboard's mediation fee form: a rule is a fixed amount or a percentage, never half of each."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any

import pytest

from vendii.core.errors import ValidationFailed
from vendii.modules.admin import hooks

hook = hooks.BEFORE["mediation_fees"]


def run(op: str, data: dict[str, Any], prev: dict[str, Any] | None = None) -> dict[str, Any]:
    asyncio.run(hook(None, None, op, data, prev))  # type: ignore[arg-type]
    return data


def test_fixed_fee_needs_an_amount_and_drops_percentage_fields() -> None:
    with pytest.raises(ValidationFailed):
        run("create", {"fee_kind": "fixed"})
    assert run("create", {"fee_kind": "fixed", "fee_amount": 5000, "fee_percent": Decimal("2")}) == \
        {"fee_kind": "fixed", "fee_amount": 5000, "fee_percent": None}
    prev = {"fee_kind": "percent", "fee_amount": None, "fee_percent": Decimal("2"), "min_fee": 100, "max_fee": None}
    assert run("update", {"fee_kind": "fixed", "fee_amount": 9000}, prev) == \
        {"fee_kind": "fixed", "fee_amount": 9000, "fee_percent": None, "min_fee": None}


def test_percentage_fee_needs_a_percentage_and_a_sane_floor_and_cap() -> None:
    with pytest.raises(ValidationFailed):
        run("create", {"fee_kind": "percent"})
    with pytest.raises(ValidationFailed):
        run("create", {"fee_kind": "percent", "fee_percent": Decimal("2"), "min_fee": 500, "max_fee": 100})
    with pytest.raises(ValidationFailed):
        run("create", {"fee_kind": "percent", "fee_percent": Decimal("2"), "max_fee": 0})
    assert run("update", {"fee_kind": "percent", "fee_percent": Decimal("2.5")}, {"fee_kind": "fixed", "fee_amount": 5000}) \
        == {"fee_kind": "percent", "fee_percent": Decimal("2.5"), "fee_amount": None}
    assert run("delete", {}, {"fee_kind": "fixed", "fee_amount": 1}) == {}
