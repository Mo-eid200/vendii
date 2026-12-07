"""Admin resource model: which tables the Owner Dashboard manages, how each column is edited,
and how raw form input becomes a safe, typed database value.

Pure module (no DB imports) so the registry and coercion rules are unit-testable.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

Kind = Literal[
    "text", "textarea", "char", "ltree", "enum", "int", "number", "money", "bool", "uuid", "ref",
    "i18n", "json", "tags", "refs", "date", "datetime", "point", "range", "image",
]
Label = Mapping[str, str]


class CoercionError(ValueError):
    def __init__(self, field: str, code: str, message: str):
        super().__init__(message)
        self.field, self.code, self.message = field, code, message


@dataclass(frozen=True)
class Field:
    name: str
    kind: Kind = "text"
    label: Label | None = None
    required: bool = False
    readonly: bool = False          # never written by the API (system-managed)
    create_only: bool = False       # settable on create, frozen afterwards (keys, codes)
    list: bool = False              # shown as a table column
    search: bool = False            # matched by the ?q= box
    filter: bool = False            # offered as a filter
    sort: bool = False
    options: Sequence[str] = ()     # enum values
    ref: str | None = None          # target resource key (ref / refs)
    ref_text: bool = False          # target primary key is text, not uuid
    cast: str | None = None         # explicit SQL type for range / char arrays
    max_length: int | None = None
    min: float | None = None
    max: float | None = None
    help: Label | None = None
    detail_only: bool = False       # heavy columns (big JSON) left out of list queries

    def __post_init__(self) -> None:
        if self.kind == "enum" and not self.options:
            raise ValueError(f"enum field {self.name} needs options")
        if self.kind in {"ref", "refs"} and not self.ref:
            raise ValueError(f"ref field {self.name} needs ref=")

    @property
    def writable(self) -> bool:
        return not self.readonly


@dataclass(frozen=True)
class Action:
    key: str
    label: Label
    confirm: bool = True
    needs_reason: bool = False
    danger: bool = False


@dataclass(frozen=True)
class Resource:
    key: str
    table: str                       # schema.table
    title: Label
    section: str
    area: str                        # permission area: '<area>.read' / '<area>.write'
    fields: Sequence[Field]
    pk: Sequence[str] = ("id",)
    label_sql: str | None = None     # SQL expression shown in reference pickers, alias t
    default_sort: str = "-created_at"
    can_create: bool = True
    can_update: bool = True
    can_delete: bool = True
    soft_delete: Mapping[str, str] | None = None  # column → SQL expression, e.g. {"deleted_at": "now()"}
    hide_deleted: str | None = None  # column: rows with it set are hidden by default
    actions: Sequence[Action] = ()
    description: Label | None = None
    country_column: str | None = None   # rows a country-scoped staff member may see/edit

    @property
    def scoped(self) -> bool:
        return self.country_column is not None

    def field(self, name: str) -> Field:
        for f in self.fields:
            if f.name == name:
                return f
        raise KeyError(name)

    @property
    def read_perm(self) -> str:
        return f"{self.area}.read"

    @property
    def write_perm(self) -> str:
        return f"{self.area}.write"


# --- coercion ---------------------------------------------------------------------------------------

LOCALE_KEY = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
LTREE = re.compile(r"^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)*$")
RANGE = re.compile(r"^[\[(][^,\[\]()]*,[^,\[\]()]*[\])]$|^empty$")


def _empty(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, dict)) and not v)


def coerce(f: Field, value: Any) -> Any:
    """Raw JSON input → Python value for the driver. Raises CoercionError with a stable code."""
    if _empty(value):
        if f.required:
            raise CoercionError(f.name, "required", "this field is required")
        return None
    k = f.kind
    try:
        if k == "image":
            s = str(value).strip()
            if not (s.startswith("https://") or s.startswith("http://") or s.startswith("/")):
                raise CoercionError(f.name, "bad_format", "upload an image or paste an https:// link")
            if len(s) > (f.max_length or 1_000):
                raise CoercionError(f.name, "too_long", "link is too long")
            return s
        if k in {"text", "textarea"}:
            s = str(value) if k == "textarea" else str(value).strip()
            limit = f.max_length or (200_000 if k == "textarea" else 2_000)
            if len(s) > limit:
                raise CoercionError(f.name, "too_long", f"at most {limit} characters")
            return s
        if k == "char":
            s = str(value).strip().upper()
            if f.max_length and len(s) != f.max_length:
                raise CoercionError(f.name, "bad_format", f"must be exactly {f.max_length} characters")
            return s
        if k == "ltree":
            s = str(value).strip()
            if not LTREE.match(s):
                raise CoercionError(f.name, "bad_format", "letters, digits and _ separated by dots")
            return s
        if k == "enum":
            s = str(value)
            if s not in f.options:
                raise CoercionError(f.name, "not_an_option", f"one of: {', '.join(f.options)}")
            return s
        if k in {"int", "money"}:
            if isinstance(value, bool):
                raise ValueError
            if isinstance(value, float) and not value.is_integer():
                raise ValueError
            n = int(Decimal(str(value)))
            _bounds(f, n)
            return n
        if k == "number":
            if isinstance(value, bool):
                raise ValueError
            d = Decimal(str(value))
            if not d.is_finite():
                raise ValueError
            _bounds(f, d)
            return d
        if k == "bool":
            if isinstance(value, bool):
                return value
            if str(value).lower() in {"true", "1", "yes", "on"}:
                return True
            if str(value).lower() in {"false", "0", "no", "off"}:
                return False
            raise ValueError
        if k == "uuid" or (k == "ref" and not f.ref_text):
            return uuid.UUID(str(value))
        if k == "ref":
            return str(value).strip()
        if k == "i18n":
            obj = json.loads(value) if isinstance(value, str) else value
            if not isinstance(obj, dict):
                raise ValueError
            out = {}
            for lang, text in obj.items():
                if not LOCALE_KEY.match(str(lang)):
                    raise CoercionError(f.name, "bad_format", f"'{lang}' is not a language code")
                if text is not None and str(text).strip():
                    out[str(lang)] = str(text).strip()
            if not out:
                if f.required:
                    raise CoercionError(f.name, "required", "add at least one language")
                return None
            return out
        if k == "json":
            obj = json.loads(value) if isinstance(value, str) else value
            if not isinstance(obj, (dict, list)):
                raise CoercionError(f.name, "bad_format", "must be a JSON object or array")
            return obj
        if k in {"tags", "refs"}:
            items = value.split(",") if isinstance(value, str) else list(value)
            items = [str(x).strip() for x in items if str(x).strip()]
            if k == "refs" and not f.ref_text:
                return [uuid.UUID(x) for x in items]
            if f.max_length:
                for x in items:
                    if len(x) > f.max_length:
                        raise CoercionError(f.name, "too_long", f"'{x}' is too long")
            if f.options:
                bad = [x for x in items if x not in f.options]
                if bad:
                    raise CoercionError(f.name, "not_an_option", f"unknown: {', '.join(bad)}")
            return list(dict.fromkeys(items))  # de-duplicate, keep order
        if k == "date":
            return value if isinstance(value, date) and not isinstance(value, datetime) else date.fromisoformat(str(value)[:10])
        if k == "datetime":
            dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
        if k == "point":
            obj = json.loads(value) if isinstance(value, str) else value
            lat, lng = float(obj["lat"]), float(obj["lng"])
            if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                raise CoercionError(f.name, "bad_format", "latitude/longitude out of range")
            return {"lat": lat, "lng": lng}
        if k == "range":
            s = str(value).strip()
            if not RANGE.match(s):
                raise CoercionError(f.name, "bad_format", "use [start,end) e.g. [2027-01-01,2027-02-01)")
            return s
    except CoercionError:
        raise
    except (ValueError, TypeError, InvalidOperation, KeyError, json.JSONDecodeError) as exc:
        raise CoercionError(f.name, "bad_format", f"not a valid {k}") from exc
    raise CoercionError(f.name, "bad_format", f"unsupported kind {k}")


def _bounds(f: Field, n: int | Decimal) -> None:
    if f.min is not None and n < f.min:
        raise CoercionError(f.name, "too_small", f"must be ≥ {f.min}")
    if f.max is not None and n > f.max:
        raise CoercionError(f.name, "too_large", f"must be ≤ {f.max}")


def coerce_payload(res: Resource, data: Mapping[str, Any], *, creating: bool) -> dict[str, Any]:
    """Validate a whole create/update body. Unknown or read-only keys are errors, not silently dropped."""
    errors: list[CoercionError] = []
    out: dict[str, Any] = {}
    known = {f.name: f for f in res.fields}
    for key in data:
        f = known.get(key)
        if f is None:
            errors.append(CoercionError(key, "unknown_field", "not an editable field"))
        elif f.readonly or (f.create_only and not creating):
            errors.append(CoercionError(key, "read_only", "this field cannot be changed"))
    for f in res.fields:
        if f.readonly or (f.create_only and not creating):
            continue
        if f.name in data:
            try:
                out[f.name] = coerce(f, data[f.name])
            except CoercionError as e:
                errors.append(e)
        elif creating and f.required:
            errors.append(CoercionError(f.name, "required", "this field is required"))
    if errors:
        raise PayloadInvalid(errors)
    return out


class PayloadInvalid(ValueError):
    def __init__(self, errors: list[CoercionError]):
        super().__init__("invalid payload")
        self.errors = errors

    def as_details(self) -> dict[str, Any]:
        return {"fields": [{"field": e.field, "code": e.code, "message": e.message} for e in self.errors]}


# --- keys for rows with single or composite primary keys ---------------------------------------------

def encode_key(values: Sequence[Any]) -> str:
    import base64

    raw = json.dumps([str(v) for v in values], separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_key(res: Resource, key: str) -> list[Any]:
    import base64

    try:
        values = json.loads(base64.urlsafe_b64decode(key + "=" * (-len(key) % 4)))
    except (ValueError, json.JSONDecodeError) as exc:
        raise CoercionError("_key", "bad_key", "malformed row key") from exc
    if not isinstance(values, list) or len(values) != len(res.pk):
        raise CoercionError("_key", "bad_key", "malformed row key")
    return [coerce(res.field(name), v) for name, v in zip(res.pk, values, strict=True)]
