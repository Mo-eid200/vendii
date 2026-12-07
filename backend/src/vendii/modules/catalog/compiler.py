"""Dynamic Category Engine: compile catalog rows into an immutable JSON Schema + UI schema.

Input is plain data (loaded by the repository); output is what goes into
catalog.category_schemas. Pure and deterministic, so the same rows always compile to the same
document and it can be unit-tested without a database.

Inheritance: attributes attached to an ancestor apply to every descendant unless the row says
is_inherited = false. A nearer node's row for the same attribute replaces the ancestor's row.

Output shape (json_schema):

    {
      "$schema": "https://json-schema.org/draft/2020-12/schema",
      "$id": "urn:vendii:category:<path>:v<version>",
      "x-category": "<path>",
      "$defs": {
        "sale":      { full draft 2020-12 object schema for a sale listing },
        "rent_long": { ... }
      }
    }

Each transaction type gets its own sub-schema because attributes and requirements differ
(a short stay needs max_guests; a sale does not). Dependent enums (model depends on make)
compile to if/then rules so standard validators enforce them.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"

WIDGET_BY_TYPE = {
    "text": "text",
    "long_text": "textarea",
    "integer": "number",
    "decimal": "number",
    "boolean": "switch",
    "enum": "select",
    "multi_enum": "chips",
    "date": "date",
    "year": "year",
    "measure": "measure",
    "reference": "reference",
}

# Where the frontend shows measures in non-SI locales. Storage is always canonical SI.
DISPLAY_UNITS = {
    "area": {"m2": ["m2", "ft2"]},
    "distance": {"km": ["km", "mi"]},
    "length": {"m": ["m", "ft"]},
    "power": {"kW": ["kW", "hp"]},
    "energy": {"kWh": ["kWh"]},
    "volume": {"l": ["l"]},
    "weight": {"kg": ["kg", "lb"]},
    "duration": {"min": ["min", "h"]},
}


class CompileError(ValueError):
    pass


@dataclass(frozen=True)
class Option:
    id: str
    value_key: str
    label_i18n: Mapping[str, str]
    parent_option_id: str | None = None
    sort_order: int = 0
    is_active: bool = True


@dataclass(frozen=True)
class AttributeDef:
    id: str
    key: str
    data_type: str
    label_i18n: Mapping[str, str]
    validation: Mapping[str, Any] = field(default_factory=dict)
    unit_kind: str | None = None
    canonical_unit: str | None = None
    help_i18n: Mapping[str, str] | None = None
    depends_on_attribute_id: str | None = None
    is_pii: bool = False
    options: Sequence[Option] = ()


@dataclass(frozen=True)
class CategoryAttribute:
    attribute_id: str
    is_required: bool = False
    is_filterable: bool = False
    filter_widget: str | None = None
    is_searchable: bool = False
    show_in_card: bool = False
    form_group: str | None = None
    sort_order: int = 0
    validation_override: Mapping[str, Any] | None = None
    applies_to_transaction_types: Sequence[str] | None = None
    is_inherited: bool = True


@dataclass(frozen=True)
class CategoryNode:
    id: str
    path: str
    name_i18n: Mapping[str, str]
    attributes: Sequence[CategoryAttribute] = ()


@dataclass(frozen=True)
class CompileInput:
    chain: Sequence[CategoryNode]              # root first, leaf last
    attributes: Mapping[str, AttributeDef]     # by attribute id
    transaction_types: Sequence[str]           # allowed for the leaf
    version: int


@dataclass(frozen=True)
class Compiled:
    json_schema: dict[str, Any]
    ui_schema: dict[str, Any]


GROUP_ORDER = ["basics", "details", "features", "equipment", "history", "rental", "payment", "location", "legacy"]


def resolve_attributes(chain: Sequence[CategoryNode]) -> list[CategoryAttribute]:
    """Walk root → leaf; nearer rows override; non-inherited rows only apply on their own node."""
    if not chain:
        raise CompileError("empty category chain")
    resolved: dict[str, CategoryAttribute] = {}
    last = len(chain) - 1
    for depth, node in enumerate(chain):
        for row in node.attributes:
            if depth < last and not row.is_inherited:
                resolved.pop(row.attribute_id, None)
                continue
            resolved[row.attribute_id] = row
    return sorted(resolved.values(), key=lambda r: (_group_rank(r.form_group), r.sort_order, r.attribute_id))


def _group_rank(group: str | None) -> int:
    return GROUP_ORDER.index(group) if group in GROUP_ORDER else len(GROUP_ORDER)


def _active_options(attr: AttributeDef) -> list[Option]:
    return sorted((o for o in attr.options if o.is_active), key=lambda o: (o.sort_order, o.value_key))


def property_schema(attr: AttributeDef, override: Mapping[str, Any] | None) -> dict[str, Any]:
    v = dict(attr.validation)
    title = attr.label_i18n.get("en") or attr.key
    s: dict[str, Any] = {"title": title, "x-label": dict(attr.label_i18n)}
    dt = attr.data_type
    if dt in {"text", "long_text"}:
        s["type"] = "string"
        s["maxLength"] = int(v.get("maxLength", 200 if dt == "text" else 5000))
        if "minLength" in v:
            s["minLength"] = int(v["minLength"])
        if "pattern" in v:
            s["pattern"] = str(v["pattern"])
    elif dt in {"integer", "year"}:
        s["type"] = "integer"
        _bounds(s, v)
    elif dt in {"decimal", "measure"}:
        s["type"] = "number"
        _bounds(s, v)
        if dt == "measure":
            if not attr.canonical_unit or not attr.unit_kind:
                raise CompileError(f"measure attribute {attr.key} needs unit_kind and canonical_unit")
            s["x-unit"] = attr.canonical_unit
            s["x-unit-kind"] = attr.unit_kind
    elif dt == "boolean":
        s["type"] = "boolean"
    elif dt == "date":
        s["type"] = "string"
        s["format"] = "date"
    elif dt == "reference":
        s["type"] = "string"
        s["format"] = "uuid"
    elif dt in {"enum", "multi_enum"}:
        keys = [o.value_key for o in _active_options(attr)]
        if "enum" in v:  # static enum defined inline on the attribute
            keys = [str(k) for k in v["enum"]]
        if not keys:
            raise CompileError(f"enum attribute {attr.key} has no active options")
        if dt == "enum":
            s["type"] = "string"
            s["enum"] = keys
        else:
            s["type"] = "array"
            s["items"] = {"type": "string", "enum": keys}
            s["uniqueItems"] = True
            if "maxItems" in v:
                s["maxItems"] = int(v["maxItems"])
    else:
        raise CompileError(f"unknown data_type {dt!r} on {attr.key}")
    if attr.is_pii:
        s["x-pii"] = True
    if override:
        s = _apply_override(attr, s, override)
    return s


def _bounds(s: dict[str, Any], v: Mapping[str, Any]) -> None:
    if "min" in v:
        s["minimum"] = v["min"]
    if "max" in v:
        s["maximum"] = v["max"]
    if "multipleOf" in v:
        s["multipleOf"] = v["multipleOf"]


def _apply_override(attr: AttributeDef, s: dict[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(s)
    for key, value in override.items():
        if key == "enum":
            allowed = set(out["enum"] if out.get("type") == "string" and "enum" in out else out.get("items", {}).get("enum", []))
            narrowed = [str(x) for x in value]
            unknown = [x for x in narrowed if x not in allowed]
            if unknown:
                raise CompileError(f"override on {attr.key} narrows to unknown options {unknown}")
            if out.get("type") == "array":
                out["items"]["enum"] = narrowed
            else:
                out["enum"] = narrowed
        elif key == "min":
            out["minimum"] = value
        elif key == "max":
            out["maximum"] = value
        elif key in {"default", "pattern", "maxLength", "minLength", "maxItems", "multipleOf"}:
            out[key] = value
        else:
            raise CompileError(f"unsupported override key {key!r} on {attr.key}")
    return out


def _dependency_rules(attr: AttributeDef, parent: AttributeDef, allowed_child_keys: list[str]) -> list[dict[str, Any]]:
    """model depends on make → one if/then per make listing the models under it."""
    by_parent: dict[str, list[str]] = {}
    parent_key_by_id = {o.id: o.value_key for o in parent.options}
    for opt in _active_options(attr):
        if opt.value_key not in allowed_child_keys:
            continue
        pkey = parent_key_by_id.get(opt.parent_option_id or "")
        if pkey is None:
            raise CompileError(f"option {attr.key}.{opt.value_key} has no parent in {parent.key}")
        by_parent.setdefault(pkey, []).append(opt.value_key)
    rules = []
    for pkey in sorted(by_parent):
        rules.append({
            "if": {"properties": {parent.key: {"const": pkey}}, "required": [parent.key]},
            "then": {"properties": {attr.key: {"enum": by_parent[pkey]}}},
        })
    # A parent value with no children listed must not accept any child value.
    childless = [o.value_key for o in _active_options(parent) if o.value_key not in by_parent]
    if childless:
        rules.append({
            "if": {"properties": {parent.key: {"enum": childless}}, "required": [parent.key]},
            "then": {"not": {"required": [attr.key]}},
        })
    return rules


def compile_category(inp: CompileInput) -> Compiled:
    leaf = inp.chain[-1]
    if not inp.transaction_types:
        raise CompileError(f"category {leaf.path} has no transaction types")
    rows = resolve_attributes(inp.chain)
    for row in rows:
        if row.attribute_id not in inp.attributes:
            raise CompileError(f"category {leaf.path} references unknown attribute {row.attribute_id}")

    defs: dict[str, Any] = {}
    ui_by_tx: dict[str, Any] = {}
    for tx in inp.transaction_types:
        props: dict[str, Any] = {}
        required: list[str] = []
        all_of: list[dict[str, Any]] = []
        fields: list[dict[str, Any]] = []
        filters: list[dict[str, Any]] = []
        card: list[str] = []
        searchable: list[str] = []
        applicable = [r for r in rows if not r.applies_to_transaction_types or tx in r.applies_to_transaction_types]
        keys_here = {inp.attributes[r.attribute_id].key for r in applicable}

        for row in applicable:
            attr = inp.attributes[row.attribute_id]
            prop = property_schema(attr, row.validation_override)
            props[attr.key] = prop
            if row.is_required:
                required.append(attr.key)
            parent: AttributeDef | None = None
            if attr.depends_on_attribute_id:
                parent = inp.attributes.get(attr.depends_on_attribute_id)
                if parent is None or parent.key not in keys_here:
                    raise CompileError(f"{attr.key} depends on an attribute not present in {leaf.path}/{tx}")
                allowed = prop["enum"] if "enum" in prop else prop["items"]["enum"]
                all_of.extend(_dependency_rules(attr, parent, allowed))

            options = None
            if attr.data_type in {"enum", "multi_enum"}:
                allowed = set(prop["enum"] if "enum" in prop else prop["items"]["enum"])
                parent_key_by_id = {o.id: o.value_key for o in parent.options} if parent else {}
                options = [
                    {
                        "value": o.value_key,
                        "label": dict(o.label_i18n),
                        **({"parent": parent_key_by_id.get(o.parent_option_id or "")} if parent else {}),
                    }
                    for o in _active_options(attr)
                    if o.value_key in allowed
                ]
            field_ui: dict[str, Any] = {
                "key": attr.key,
                "widget": WIDGET_BY_TYPE[attr.data_type],
                "label": dict(attr.label_i18n),
                "required": row.is_required,
                "group": row.form_group or "details",
            }
            if attr.help_i18n:
                field_ui["help"] = dict(attr.help_i18n)
            if options is not None:
                field_ui["options"] = options
            if parent is not None:
                field_ui["depends_on"] = parent.key
            if attr.data_type == "measure":
                field_ui["unit"] = attr.canonical_unit
                field_ui["unit_kind"] = attr.unit_kind
                field_ui["display_units"] = DISPLAY_UNITS.get(attr.unit_kind or "", {}).get(
                    attr.canonical_unit or "", [attr.canonical_unit]
                )
            for bound, src in (("min", "minimum"), ("max", "maximum")):
                if src in prop:
                    field_ui[bound] = prop[src]
            if "default" in prop:
                field_ui["default"] = prop["default"]
            if attr.is_pii:
                field_ui["pii"] = True
            fields.append(field_ui)

            if row.is_filterable:
                filt: dict[str, Any] = {
                    "key": attr.key,
                    "widget": row.filter_widget or _default_filter_widget(attr.data_type),
                    "label": dict(attr.label_i18n),
                    "data_type": attr.data_type,
                }
                if options is not None:
                    filt["options"] = options
                if parent is not None:
                    filt["depends_on"] = parent.key
                if attr.data_type == "measure":
                    filt["unit"] = attr.canonical_unit
                filters.append(filt)
            if row.show_in_card:
                card.append(attr.key)
            if row.is_searchable:
                searchable.append(attr.key)

        sub: dict[str, Any] = {
            "type": "object",
            "title": f"{leaf.name_i18n.get('en', leaf.path)} — {tx}",
            "additionalProperties": False,
            "properties": props,
        }
        if required:
            sub["required"] = required
        if all_of:
            sub["allOf"] = all_of
        defs[tx] = sub

        groups: list[dict[str, Any]] = []
        for f in fields:
            if not groups or groups[-1]["key"] != f["group"]:
                groups.append({"key": f["group"], "fields": []})
            groups[-1]["fields"].append({k: v for k, v in f.items() if k != "group"})
        ui_by_tx[tx] = {"groups": groups, "filters": filters, "card": card, "searchable": searchable}

    json_schema = {
        "$schema": JSON_SCHEMA_DIALECT,
        "$id": f"urn:vendii:category:{leaf.path}:v{inp.version}",
        "x-category": leaf.path,
        "x-version": inp.version,
        "$defs": defs,
    }
    ui_schema = {"category": leaf.path, "version": inp.version, "by_transaction_type": ui_by_tx}
    return Compiled(json_schema=json_schema, ui_schema=ui_schema)


def _default_filter_widget(data_type: str) -> str:
    return {
        "integer": "range",
        "decimal": "range",
        "year": "range",
        "measure": "range",
        "boolean": "toggle",
        "enum": "multi_select",
        "multi_enum": "multi_select",
    }.get(data_type, "text")
