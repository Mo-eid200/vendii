"""Validate listing attributes against a compiled category schema, project them for filtering,
and convert measures between canonical SI units and display units."""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from vendii.core.errors import ValidationFailed


@dataclass(frozen=True, slots=True)
class FieldError:
    field: str
    code: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"field": self.field, "code": self.code, "message": self.message}


def schema_for(json_schema: Mapping[str, Any], transaction_type: str, *, draft: bool) -> dict[str, Any]:
    defs = json_schema.get("$defs", {})
    if transaction_type not in defs:
        raise ValidationFailed(
            "this category does not support that transaction type",
            code="transaction_type_not_allowed",
            details={"allowed": sorted(defs)},
        )
    sub = copy.deepcopy(defs[transaction_type])
    sub["$schema"] = json_schema.get("$schema")
    if draft:
        # Drafts may be incomplete but what is filled in must still be valid.
        sub.pop("required", None)
    out: dict[str, Any] = sub
    return out


@lru_cache(maxsize=512)
def _validator(schema_json: bytes) -> Draft202012Validator:
    schema = json.loads(schema_json)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)


def _code(err: ValidationError) -> str:
    return {
        "required": "required",
        "enum": "not_an_option",
        "type": "wrong_type",
        "minimum": "too_small",
        "maximum": "too_large",
        "pattern": "bad_format",
        "format": "bad_format",
        "maxLength": "too_long",
        "minLength": "too_short",
        "additionalProperties": "unknown_field",
        "uniqueItems": "duplicate",
        "not": "not_allowed",
        "const": "not_allowed",
    }.get(str(err.validator), "invalid")


def _field(err: ValidationError) -> str:
    if err.validator == "required":
        # message: "'bedrooms' is a required property"
        return str(err.message).split("'")[1] if "'" in err.message else ""
    if err.validator == "additionalProperties":
        extras = [p for p in err.message.split("'")[1::2]]
        return extras[0] if extras else ""
    path = [str(p) for p in err.absolute_path]
    return path[0] if path else ""


def collect_errors(json_schema: Mapping[str, Any], transaction_type: str, attributes: Mapping[str, Any],
                   *, draft: bool) -> list[FieldError]:
    schema = schema_for(json_schema, transaction_type, draft=draft)
    validator = _validator(json.dumps(schema, sort_keys=True).encode())
    errors: dict[tuple[str, str], FieldError] = {}

    def walk(err: ValidationError) -> None:
        # if/then failures surface as nested context; report the leaf cause.
        if err.context:
            for sub in err.context:
                walk(sub)
            return
        fe = FieldError(_field(err), _code(err), err.message)
        errors.setdefault((fe.field, fe.code), fe)

    for err in validator.iter_errors(dict(attributes)):
        walk(err)
    return sorted(errors.values(), key=lambda e: (e.field, e.code))


def validate_attributes(json_schema: Mapping[str, Any], transaction_type: str, attributes: Mapping[str, Any],
                        *, draft: bool) -> None:
    errs = collect_errors(json_schema, transaction_type, attributes, draft=draft)
    if errs:
        raise ValidationFailed(
            "some listing details are missing or invalid",
            details={"fields": [e.as_dict() for e in errs]},
        )


# --- projections for fast filtering -----------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Projection:
    numeric: list[tuple[str, Decimal]]   # (attribute_key, value)
    options: list[tuple[str, str]]       # (attribute_key, option_key)


def project(json_schema: Mapping[str, Any], transaction_type: str, attributes: Mapping[str, Any]) -> Projection:
    props = json_schema["$defs"][transaction_type]["properties"]
    numeric: list[tuple[str, Decimal]] = []
    options: list[tuple[str, str]] = []
    for key, value in attributes.items():
        prop = props.get(key)
        if prop is None or value is None:
            continue
        t = prop.get("type")
        if t in {"integer", "number"} and not isinstance(value, bool):
            numeric.append((key, Decimal(str(value))))
        elif t == "boolean":
            numeric.append((key, Decimal(1 if value else 0)))
        elif t == "string" and "enum" in prop:
            options.append((key, str(value)))
        elif t == "array" and "enum" in prop.get("items", {}):
            options.extend((key, str(v)) for v in value)
    return Projection(sorted(numeric), sorted(options))


def public_attributes(json_schema: Mapping[str, Any], transaction_type: str,
                      attributes: Mapping[str, Any]) -> dict[str, Any]:
    """Drop PII attributes (e.g. VIN) for anyone who is not the owner."""
    props = json_schema.get("$defs", {}).get(transaction_type, {}).get("properties", {})
    return {k: v for k, v in attributes.items() if not props.get(k, {}).get("x-pii")}


# --- units ----------------------------------------------------------------------------------------

_TO_CANONICAL: dict[str, tuple[str, Decimal]] = {
    "m2": ("m2", Decimal(1)),
    "ft2": ("m2", Decimal("0.09290304")),
    "km": ("km", Decimal(1)),
    "mi": ("km", Decimal("1.609344")),
    "m": ("m", Decimal(1)),
    "ft": ("m", Decimal("0.3048")),
    "kW": ("kW", Decimal(1)),
    "hp": ("kW", Decimal("0.745699872")),
    "kWh": ("kWh", Decimal(1)),
    "kg": ("kg", Decimal(1)),
    "lb": ("kg", Decimal("0.45359237")),
    "l": ("l", Decimal(1)),
    "min": ("min", Decimal(1)),
    "h": ("min", Decimal(60)),
}


def to_canonical(value: Decimal | int | float, unit: str, canonical: str) -> Decimal:
    target, factor = _TO_CANONICAL[unit]
    if target != canonical:
        raise ValueError(f"cannot convert {unit} to {canonical}")
    return Decimal(str(value)) * factor


def from_canonical(value: Decimal | int | float, canonical: str, unit: str) -> Decimal:
    target, factor = _TO_CANONICAL[unit]
    if target != canonical:
        raise ValueError(f"cannot convert {canonical} to {unit}")
    return Decimal(str(value)) / factor
