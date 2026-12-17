"""New projects: the readable address, the "from" price, the bedroom range, what a project needs before it is shown,
and the checks on the payment plan, amenities, map point and dates."""

from __future__ import annotations

from datetime import date

import pydantic
import pytest

from vendii.modules.listing import projects as pj


def test_slug_is_readable_latin() -> None:
    assert pj.slugify("Rezidenca Blloku, Faza 2") == "rezidenca-blloku-faza-2"
    assert pj.slugify("Kompleksi Lumë & Diell") == "kompleksi-lume-diell"
    assert pj.slugify("  --Tirana   Garden--  ") == "tirana-garden"
    assert pj.slugify("برج النيل") == ""
    assert len(pj.slugify("a" * 200)) <= 60


def test_price_from_uses_the_main_currency() -> None:
    units = [{"price_amount": 9_000_000, "price_currency": "EUR"}, {"price_amount": 12_000_000, "price_currency": "EUR"},
             {"price_amount": 500_000, "price_currency": "ALL"}, {"price_amount": None, "price_currency": None}]
    assert pj.price_from(units) == {"amount": 9_000_000, "currency": "EUR"}
    assert pj.price_from([{"price_amount": None, "price_currency": None}]) is None
    assert pj.price_from([]) is None


def test_bedroom_range() -> None:
    assert pj.bedroom_range([{"bedrooms": 3}, {"bedrooms": 1}, {"bedrooms": None}, {"bedrooms": 2}]) == [1, 3]
    assert pj.bedroom_range([{"bedrooms": None}]) is None


def test_what_publishing_needs() -> None:
    ready = {"location_id": "x", "photo_ids": [1, 2, 3], "summary": "Apartamente prane liqenit me pamje te hapur",
             "description": None, "stage": "under_construction", "handover_on": date(2028, 6, 30)}
    assert pj.missing_for_publish(ready) == []
    assert pj.missing_for_publish({**ready, "photo_ids": [1, 2]}) == ["photos"]
    assert pj.missing_for_publish({**ready, "handover_on": None}) == ["handover_on"]
    assert pj.missing_for_publish({**ready, "handover_on": None, "stage": "completed"}) == []
    assert pj.missing_for_publish({"stage": "planned"}) == ["location", "photos", "description", "handover_on"]


def test_payment_plan_must_add_up() -> None:
    plan = [{"label": "On signing", "percent": 30}, {"label": "Frame", "percent": 40, "when": "2027"},
            {"label": "Handover", "percent": 30}]
    assert len(pj.ProjectPatch(payment_plan=plan).payment_plan or []) == 3
    with pytest.raises(pydantic.ValidationError, match="100%"):
        pj.ProjectPatch(payment_plan=plan[:2])
    with pytest.raises(pydantic.ValidationError):
        pj.ProjectPatch(payment_plan=[{"label": "All", "percent": 0}])


def test_amenities_are_from_the_list_and_deduplicated() -> None:
    assert pj.ProjectPatch(amenities=["pool", "gym", "pool"]).amenities == ["gym", "pool"]
    with pytest.raises(pydantic.ValidationError, match="unknown amenities"):
        pj.ProjectPatch(amenities=["helipad"])


def test_point_and_dates() -> None:
    with pytest.raises(pydantic.ValidationError, match="both latitude and longitude"):
        pj.ProjectPatch(lat=41.3)
    with pytest.raises(pydantic.ValidationError, match="before the start"):
        pj.ProjectPatch(starts_on=date(2027, 1, 1), handover_on=date(2026, 1, 1))
    with pytest.raises(pydantic.ValidationError, match="already happened"):
        pj.UpdateIn(happened_on=date(2999, 1, 1), title="Roof done")
