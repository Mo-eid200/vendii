"""The dashboard registry must match the real database: every field is a real column with a
compatible type, required fields are NOT NULL without default, secrets are never exposed."""

from __future__ import annotations

import json

import pytest

from tests.unit.test_listing_and_search import _psql, pg_available
from vendii.modules.admin.registry import RESOURCES, check_registry

SECRET_COLUMNS = {"password_hash", "token_hash", "code_hash", "secret_enc", "reservation_amount_enc", "fingerprint_hash",
                  "ical_export_token", "value_hash"}

# registry kind → acceptable Postgres udt names (vanilla shim maps geography → bytea)
COMPATIBLE = {
    "text": {"text", "citext", "bpchar", "varchar"}, "textarea": {"text"}, "char": {"bpchar", "text"},
    "ltree": {"ltree"}, "enum": {"text", "bpchar"}, "int": {"int2", "int4", "int8"}, "money": {"int8", "int4"},
    "number": {"numeric"}, "bool": {"bool"}, "uuid": {"uuid"}, "i18n": {"jsonb"}, "json": {"jsonb"},
    "tags": {"_text", "_bpchar"}, "refs": {"_uuid"}, "date": {"date"}, "datetime": {"timestamptz"},
    "point": {"geography", "bytea"}, "range": {"daterange", "tstzrange"},
}


def test_registry_is_consistent():
    assert check_registry() == []


def test_no_secret_columns_exposed():
    for r in RESOURCES.values():
        assert not ({f.name for f in r.fields} & SECRET_COLUMNS), r.key


@pytest.mark.skipif(not pg_available, reason="needs the vanilla test database")
def test_every_field_matches_a_real_column():
    out = _psql(
        "SELECT json_agg(json_build_object('t', table_schema || '.' || table_name, 'c', column_name, 'u', udt_name, "
        "'null', is_nullable = 'YES', 'def', column_default IS NOT NULL)) FROM information_schema.columns "
        "WHERE table_schema NOT IN ('pg_catalog','information_schema','public')")
    cols = {(c["t"], c["c"]): c for c in json.loads(out.stdout)}
    problems = []
    for r in RESOURCES.values():
        for f in r.fields:
            col = cols.get((r.table, f.name))
            if col is None:
                problems.append(f"{r.key}.{f.name}: no column {r.table}.{f.name}")
                continue
            kind = f.kind
            if kind == "ref":
                ok = {"text", "bpchar"} if f.ref_text else {"uuid"}
            else:
                ok = COMPATIBLE[kind]
            if col["u"] not in ok:
                problems.append(f"{r.key}.{f.name}: kind {kind} vs column type {col['u']}")
            if r.can_create and not col["null"] and not col["def"] and not f.required and not f.readonly:
                problems.append(f"{r.key}.{f.name}: NOT NULL without default but not marked required")
    assert problems == [], "\n".join(problems)
