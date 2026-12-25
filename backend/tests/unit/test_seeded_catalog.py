"""Compile every seeded leaf category straight from the database rows (migration 0004) and validate
the demo listings against the result. Needs the vanilla test DB from tests/sql/run_vanilla.sh."""

from __future__ import annotations

import json

import pytest

from tests.unit.test_listing_and_search import _psql, pg_available
from vendii.modules.catalog.compiler import (
    AttributeDef,
    CategoryAttribute,
    CategoryNode,
    CompileInput,
    Option,
    compile_category,
)
from vendii.modules.catalog.validation import collect_errors

pytestmark = pytest.mark.skipif(not pg_available, reason="needs the vanilla test database")


def q(sql: str) -> list[dict]:
    res = _psql(f"SELECT coalesce(json_agg(t), '[]') FROM ({sql}) t")
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


@pytest.fixture(scope="module")
def compiled() -> dict[str, dict]:
    cats = q("SELECT id, path::text AS path, name_i18n, is_leaf FROM catalog.categories")
    ca = q("SELECT * FROM catalog.category_attributes")
    defs = q("SELECT * FROM catalog.attribute_definitions")
    opts = q("SELECT * FROM catalog.attribute_options")
    tx = q("SELECT category_id, transaction_type FROM catalog.category_transaction_types")
    options: dict[str, list[Option]] = {}
    for o in opts:
        options.setdefault(o["attribute_id"], []).append(Option(o["id"], o["value_key"], o["label_i18n"],
                                                                o["parent_option_id"], o["sort_order"], o["is_active"]))
    attrs = {d["id"]: AttributeDef(d["id"], d["key"], d["data_type"], d["label_i18n"], d["validation"], d["unit_kind"],
                                   d["canonical_unit"], d["help_i18n"], d["depends_on_attribute_id"], d["is_pii"],
                                   options.get(d["id"], [])) for d in defs}
    rows_by_cat: dict[str, list[CategoryAttribute]] = {}
    for r in ca:
        rows_by_cat.setdefault(r["category_id"], []).append(CategoryAttribute(
            r["attribute_id"], r["is_required"], r["is_filterable"], r["filter_widget"], r["is_searchable"],
            r["show_in_card"], r["form_group"], r["sort_order"], r["validation_override"],
            r["applies_to_transaction_types"], r["is_inherited"]))
    by_path = {c["path"]: c for c in cats}
    out = {}
    for leaf in (c for c in cats if c["is_leaf"]):
        parts = leaf["path"].split(".")
        chain = [by_path[".".join(parts[: i + 1])] for i in range(len(parts))]
        nodes = [CategoryNode(c["id"], c["path"], c["name_i18n"], rows_by_cat.get(c["id"], [])) for c in chain]
        txs = sorted(t["transaction_type"] for t in tx if t["category_id"] == leaf["id"])
        out[leaf["path"]] = compile_category(CompileInput(nodes, attrs, txs, 1)).json_schema
    return out


def test_every_leaf_compiles(compiled):
    assert len(compiled) == 34  # 11 real estate (with hotels and stays) + 5 vehicles + 18 jobs
    assert set(compiled["real_estate.hospitality"]["$defs"]) == {"rent_short"}
    assert set(compiled["real_estate.residential.apartments"]["$defs"]) == {"rent_long", "rent_short", "sale"}
    ev = compiled["vehicles.electric_vehicles.electric_cars"]["$defs"]["sale"]["properties"]
    assert ev["fuel_type"]["enum"] == ["electric"] and "battery_kwh" in ev


def test_demo_listings_are_valid(compiled):
    from vendii.devseed_data import CARS, REAL_ESTATE

    for title, _, _, tx, _, attrs in REAL_ESTATE:
        path = ("real_estate.residential.villas" if "Villa" in title else
                "real_estate.residential.apartments" if ("apart" in title.lower() or "studio" in title.lower())
                else "real_estate.residential.houses")
        assert collect_errors(compiled[path], tx, attrs, draft=False) == [], title
    for path, title, _, attrs in CARS:
        assert collect_errors(compiled[path], "sale", attrs, draft=False) == [], title


def test_seeded_model_must_match_make(compiled):
    schema = compiled["vehicles.cars"]
    bad = {"make": "bmw", "model": "golf", "year": 2019, "mileage_km": 1, "fuel_type": "diesel", "transmission": "manual"}
    assert [(e.field, e.code) for e in collect_errors(schema, "sale", bad, draft=False)] == [("model", "not_an_option")]


def test_vehicles_rent_and_motorcycles_offer_only_motorcycle_makes(compiled):
    cars = compiled["vehicles.cars"]["$defs"]
    assert set(cars) == {"sale", "rent_short", "rent_long"}
    car_makes = set(cars["sale"]["properties"]["make"]["enum"])
    moto_makes = set(compiled["vehicles.motorcycles"]["$defs"]["sale"]["properties"]["make"]["enum"])
    assert {"bmw", "toyota", "fiat", "mercedes_benz", "other"} <= car_makes and len(car_makes) > 80
    assert "yamaha" in moto_makes and "fiat" not in moto_makes


def test_jobs_have_their_own_fields(compiled):
    job = compiled["jobs.it_software"]["$defs"]["job"]
    assert {"employment_type", "work_mode"} <= set(job["required"])
    assert "remote" in job["properties"]["work_mode"]["enum"]
