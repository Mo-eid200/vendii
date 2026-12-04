"""Every admin resource's generated SQL runs on real PostgreSQL (list, count, get, lookup), and a
full create → update → delete round trip works for representative resources. All in rolled-back
transactions on the vanilla test database."""

from __future__ import annotations

import pytest

from tests.unit.test_listing_and_search import _psql, _render, pg_available
from vendii.modules.admin import sqlgen
from vendii.modules.admin.model import CoercionError, PayloadInvalid, coerce_payload, decode_key, encode_key
from vendii.modules.admin.registry import RESOURCES

pytestmark = pytest.mark.skipif(not pg_available, reason="needs the vanilla test database")


@pytest.fixture(autouse=True)
def _no_postgis(monkeypatch):
    monkeypatch.setattr(sqlgen, "POSTGIS", False)


def run(*statements: str) -> str:
    res = _psql("BEGIN;\n" + "\n".join(s.rstrip(";") + ";" for s in statements) + "\nROLLBACK;")
    assert res.returncode == 0, res.stderr
    return res.stdout


FAKE = {"uuid": "00000000-0000-7000-8000-000000000000", "ref": "00000000-0000-7000-8000-000000000000",
        "text": "x", "char": "XX", "int": 1, "date": "2027-01-01", "enum": None}


@pytest.mark.parametrize("key", sorted(RESOURCES))
def test_list_get_lookup_sql_runs(key):
    res = RESOURCES[key]
    sql, count_sql, params = sqlgen.build_list(res, sqlgen.ListQuery(q="a", page=2, page_size=5))
    statements = [_render(sql, params), _render(count_sql, params)]
    filt = next((f for f in res.fields if f.filter and f.kind in {"bool", "enum", "text"}), None)
    if filt:
        value = True if filt.kind == "bool" else (filt.options[0] if filt.kind == "enum" else "x")
        s2, _c2, p2 = sqlgen.build_list(res, sqlgen.ListQuery(filters={filt.name: value}))
        statements += [_render(s2, p2)]
    key_values = []
    for name in res.pk:
        f = res.field(name)
        key_values.append(FAKE["text"] if f.ref_text else FAKE.get(f.kind, "x"))
    g, gp = sqlgen.build_get(res, key_values)
    statements.append(_render(g, gp))
    if len(res.pk) == 1:
        l1, lp1 = sqlgen.build_lookup(res, "a", None)
        l2, lp2 = sqlgen.build_lookup(res, None, [str(key_values[0])])
        statements += [_render(l1, lp1), _render(l2, lp2)]
    run(*statements)


def roundtrip(key: str, create: dict, update: dict, system: dict | None = None, setup: str = "") -> str:
    res = RESOURCES[key]
    data = coerce_payload(res, create, creating=True)
    ins, ip = sqlgen.build_insert(res, data, system)
    out = run(setup, _render(ins, ip))
    pk = [line for line in out.splitlines() if line and not line.startswith(("BEGIN", "INSERT", "ROLLBACK"))][-1]
    key_values = [create.get(n) or (system or {}).get(n) for n in res.pk] if len(res.pk) > 1 or res.pk[0] in create \
        else [pk.split("|")[0]]
    upd = sqlgen.build_update(res, key_values, coerce_payload(res, update, creating=False))
    assert upd is not None
    dele, dp = sqlgen.build_delete(res, key_values)
    get, gp = sqlgen.build_get(res, key_values)
    return run(setup, _render(ins, ip), _render(upd[0], upd[1]), _render(get, gp), _render(dele, dp))


def test_roundtrip_sector_with_i18n_and_char_arrays():
    out = roundtrip("sectors", {"key": "electronics", "name_i18n": {"en": "Electronics", "ar": "إلكترونيات"},
                                "launched_countries": ["AL"], "capabilities": ["negotiation"], "sort_order": 3},
                    {"name_i18n": {"en": "Electronics & phones"}, "is_active": True})
    assert "Electronics & phones" in out


def test_roundtrip_category_with_system_path():
    roundtrip("categories", {"sector_key": "vehicles", "slug": "boats", "name_i18n": {"en": "Boats"}, "is_leaf": True},
              {"icon": "ship"}, system={"path": "vehicles.boats", "depth": 2})


def test_roundtrip_composite_key_and_tags():
    roundtrip("ui_strings", {"namespace": "home", "key": "title", "locale": "ar", "value": "اعثر على بيتك"},
              {"value": "اعثر على بيتك القادم", "status": "approved"})


def test_roundtrip_settings_json_and_flags():
    roundtrip("settings", {"key": "test.limit", "value": {"max": 5}, "description": "t"}, {"value": [1, 2]})
    roundtrip("feature_flags", {"key": "test_flag", "enabled": True, "rules": {"countries": ["AL"]}}, {"enabled": False})


def test_roundtrip_range_money_and_soft_delete():
    roundtrip("homepage_sections", {"key": "promo_test", "kind": "hero", "config": {"title": {"en": "Hi"}}, "sort_order": 1},
              {"is_active": False})
    roundtrip("fx_rates", {"base": "ALL", "quote": "EUR", "as_of": "2026-12-01", "rate": "0.0105", "source": "boa"},
              {"rate": "0.0106"})


def test_soft_delete_is_an_update():
    sql, _ = sqlgen.build_delete(RESOURCES["users"], ["00000000-0000-7000-8000-000000000000"])
    assert sql.startswith('UPDATE "identity"."users"') and "'deleted'" in sql and "now()" in sql
    sql, _ = sqlgen.build_delete(RESOURCES["ui_strings"], ["a", "b", "en"])
    assert sql.startswith("DELETE")


def test_payload_rules():
    res = RESOURCES["categories"]
    with pytest.raises(PayloadInvalid) as exc:
        coerce_payload(res, {"path": "x", "slug": "", "evil": 1, "name_i18n": {"en": ""}}, creating=True)
    codes = {(e.field, e.code) for e in exc.value.errors}
    assert {("path", "read_only"), ("evil", "unknown_field"), ("slug", "required"),
            ("name_i18n", "required"), ("sector_key", "required")} <= codes
    with pytest.raises(PayloadInvalid) as exc:
        coerce_payload(res, {"sector_key": "vehicles"}, creating=False)   # create_only
    assert exc.value.errors[0].code == "read_only"
    with pytest.raises(PayloadInvalid):
        coerce_payload(RESOURCES["attribute_definitions"], {"key": "k", "label_i18n": {"en": "K"}, "data_type": "blob"},
                       creating=True)


def test_keys_roundtrip_and_reject_garbage():
    res = RESOURCES["ui_strings"]
    assert decode_key(res, encode_key(["home", "title", "ar"])) == ["home", "title", "ar"]
    with pytest.raises(CoercionError):
        decode_key(res, "not-base64!!")
    with pytest.raises(CoercionError):
        decode_key(RESOURCES["users"], encode_key(["not-a-uuid"]))


def test_identifiers_cannot_be_injected():
    with pytest.raises(ValueError):
        sqlgen.q('x"; DROP TABLE y; --')
    with pytest.raises(ValueError):
        sqlgen.build_list(RESOURCES["users"], sqlgen.ListQuery(sort="password_hash"))
