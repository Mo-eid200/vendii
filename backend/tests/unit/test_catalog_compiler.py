from __future__ import annotations

from decimal import Decimal

import pytest

from vendii.core.errors import ValidationFailed
from vendii.modules.catalog.compiler import (
    AttributeDef,
    CategoryAttribute,
    CategoryNode,
    CompileError,
    CompileInput,
    Option,
    compile_category,
    resolve_attributes,
)
from vendii.modules.catalog.validation import (
    collect_errors,
    from_canonical,
    project,
    public_attributes,
    to_canonical,
    validate_attributes,
)


def opts(*keys: str, parent: str | None = None, prefix: str = "o") -> list[Option]:
    return [Option(id=f"{prefix}-{k}", value_key=k, label_i18n={"en": k.title()}, parent_option_id=parent, sort_order=i)
            for i, k in enumerate(keys)]


MAKE = AttributeDef("a-make", "make", "enum", {"en": "Make", "sq": "Marka"},
                    options=opts("bmw", "tesla", "lada", prefix="make"))
MODEL = AttributeDef(
    "a-model", "model", "enum", {"en": "Model"}, depends_on_attribute_id="a-make",
    options=[*opts("x5", "series_3", parent="make-bmw", prefix="model"),
             *opts("model_3", "model_y", parent="make-tesla", prefix="model")],
)
YEAR = AttributeDef("a-year", "year", "year", {"en": "Year"}, validation={"min": 1950, "max": 2027})
MILEAGE = AttributeDef("a-km", "mileage_km", "measure", {"en": "Mileage"}, unit_kind="distance",
                       canonical_unit="km", validation={"min": 0, "max": 2_000_000})
FUEL = AttributeDef("a-fuel", "fuel_type", "enum", {"en": "Fuel"}, options=opts("petrol", "diesel", "electric", prefix="fuel"))
VIN = AttributeDef("a-vin", "vin", "text", {"en": "VIN"}, validation={"pattern": "^[A-HJ-NPR-Z0-9]{17}$"}, is_pii=True)
BATTERY = AttributeDef("a-bat", "battery_kwh", "measure", {"en": "Battery"}, unit_kind="energy",
                       canonical_unit="kWh", validation={"min": 1, "max": 300})
EXTRAS = AttributeDef("a-ext", "extras", "multi_enum", {"en": "Extras"}, options=opts("sunroof", "towbar", prefix="ext"))
GUESTS = AttributeDef("a-guests", "max_guests", "integer", {"en": "Guests"}, validation={"min": 1, "max": 50})

ATTRS = {a.id: a for a in (MAKE, MODEL, YEAR, MILEAGE, FUEL, VIN, BATTERY, EXTRAS, GUESTS)}

VEHICLES = CategoryNode("c-veh", "vehicles", {"en": "Vehicles"}, [
    CategoryAttribute("a-make", is_required=True, is_filterable=True, show_in_card=True, form_group="basics", sort_order=1),
    CategoryAttribute("a-model", is_required=True, is_filterable=True, form_group="basics", sort_order=2),
    CategoryAttribute("a-year", is_required=True, is_filterable=True, filter_widget="range", form_group="basics", sort_order=3),
    CategoryAttribute("a-km", is_required=True, is_filterable=True, form_group="basics", sort_order=4),
    CategoryAttribute("a-fuel", is_required=True, is_filterable=True, form_group="basics", sort_order=5),
    CategoryAttribute("a-vin", form_group="details", sort_order=10),
    CategoryAttribute("a-ext", form_group="features", sort_order=11),
    CategoryAttribute("a-guests", form_group="details", sort_order=20, is_inherited=False),
])
EV = CategoryNode("c-ev", "vehicles.electric_vehicles", {"en": "EVs"}, [
    CategoryAttribute("a-fuel", is_required=True, form_group="basics", sort_order=5,
                      validation_override={"enum": ["electric"], "default": "electric"}),
    CategoryAttribute("a-bat", is_required=True, is_filterable=True, form_group="basics", sort_order=6),
])
EV_CARS = CategoryNode("c-evcars", "vehicles.electric_vehicles.electric_cars", {"en": "Electric cars"})


def compile_ev(version: int = 3) -> tuple[dict, dict]:
    out = compile_category(CompileInput([VEHICLES, EV, EV_CARS], ATTRS, ["sale"], version))
    return out.json_schema, out.ui_schema


GOOD = {"make": "tesla", "model": "model_3", "year": 2022, "mileage_km": 41000, "fuel_type": "electric",
        "battery_kwh": 60}


def test_inheritance_override_and_non_inherited_rows():
    keys = [ATTRS[r.attribute_id].key for r in resolve_attributes([VEHICLES, EV, EV_CARS])]
    assert "max_guests" not in keys                      # is_inherited = false stays on its own node
    assert keys.count("fuel_type") == 1                   # EV row replaced the vehicles row
    assert keys[:2] == ["make", "model"]                  # basics group first, by sort order


def test_compiled_document_is_versioned_draft_2020_12():
    schema, ui = compile_ev(version=3)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == "urn:vendii:category:vehicles.electric_vehicles.electric_cars:v3"
    sale = schema["$defs"]["sale"]
    assert sale["additionalProperties"] is False
    assert sale["properties"]["fuel_type"]["enum"] == ["electric"]
    assert sale["properties"]["mileage_km"]["x-unit"] == "km"
    assert ui["by_transaction_type"]["sale"]["groups"][0]["key"] == "basics"


def test_compilation_is_deterministic():
    assert compile_ev() == compile_ev()


def test_valid_listing_passes():
    schema, _ = compile_ev()
    validate_attributes(schema, "sale", GOOD, draft=False)


def test_dependent_enum_rejects_model_of_another_make():
    schema, _ = compile_ev()
    errs = collect_errors(schema, "sale", {**GOOD, "model": "x5"}, draft=False)
    assert [(e.field, e.code) for e in errs] == [("model", "not_an_option")]


def test_make_without_models_cannot_carry_a_model():
    schema, _ = compile_ev()
    errs = collect_errors(schema, "sale", {**GOOD, "make": "lada", "model": "model_3"}, draft=False)
    assert errs, "lada has no models listed, so any model must be rejected"


def test_override_narrows_options():
    schema, _ = compile_ev()
    errs = collect_errors(schema, "sale", {**GOOD, "fuel_type": "diesel"}, draft=False)
    assert ("fuel_type", "not_an_option") in [(e.field, e.code) for e in errs]


def test_draft_allows_missing_but_not_invalid():
    schema, _ = compile_ev()
    validate_attributes(schema, "sale", {"make": "bmw"}, draft=True)
    with pytest.raises(ValidationFailed) as exc:
        validate_attributes(schema, "sale", {"year": 1800}, draft=True)
    assert exc.value.details["fields"][0] == {"field": "year", "code": "too_small",
                                              "message": "1800 is less than the minimum of 1950"}


def test_full_validation_reports_every_missing_field_and_unknown_fields():
    schema, _ = compile_ev()
    errs = collect_errors(schema, "sale", {"make": "bmw", "colour": "red"}, draft=False)
    codes = {(e.field, e.code) for e in errs}
    assert ("colour", "unknown_field") in codes
    assert {("year", "required"), ("mileage_km", "required"), ("battery_kwh", "required")} <= codes


def test_transaction_type_must_be_allowed():
    schema, _ = compile_ev()
    with pytest.raises(ValidationFailed) as exc:
        validate_attributes(schema, "rent_short", GOOD, draft=False)
    assert exc.value.code == "transaction_type_not_allowed"


def test_tx_specific_attributes():
    rooms = CategoryNode("c-r", "real_estate.rooms", {"en": "Rooms"}, [
        CategoryAttribute("a-guests", is_required=True, applies_to_transaction_types=["rent_short"]),
        CategoryAttribute("a-year"),
    ])
    out = compile_category(CompileInput([rooms], ATTRS, ["rent_long", "rent_short"], 1)).json_schema
    assert "max_guests" not in out["$defs"]["rent_long"]["properties"]
    assert out["$defs"]["rent_short"]["required"] == ["max_guests"]


def test_projection_and_pii():
    schema, _ = compile_ev()
    attrs = {**GOOD, "vin": "5YJ3E1EA7KF317000", "extras": ["towbar", "sunroof"]}
    validate_attributes(schema, "sale", attrs, draft=False)
    p = project(schema, "sale", attrs)
    assert ("battery_kwh", Decimal(60)) in p.numeric
    assert ("extras", "sunroof") in p.options and ("make", "tesla") in p.options
    assert "vin" not in public_attributes(schema, "sale", attrs)


def test_bad_override_is_a_compile_error():
    bad = CategoryNode("c-x", "vehicles.x", {"en": "X"}, [
        CategoryAttribute("a-fuel", validation_override={"enum": ["hydrogen"]}),
    ])
    with pytest.raises(CompileError, match="unknown options"):
        compile_category(CompileInput([VEHICLES, bad], ATTRS, ["sale"], 1))


def test_dependency_without_parent_is_a_compile_error():
    lonely = CategoryNode("c-l", "lonely", {"en": "L"}, [CategoryAttribute("a-model")])
    with pytest.raises(CompileError, match="depends on"):
        compile_category(CompileInput([lonely], ATTRS, ["sale"], 1))


def test_units_roundtrip():
    assert to_canonical(1000, "ft2", "m2") == Decimal("92.90304000")
    assert round(from_canonical(to_canonical(150, "hp", "kW"), "kW", "hp"), 6) == 150
    with pytest.raises(ValueError):
        to_canonical(1, "kg", "m2")
