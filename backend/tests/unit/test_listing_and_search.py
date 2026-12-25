from __future__ import annotations

import os
import re
import shutil
import subprocess
import uuid
from datetime import date, datetime
from decimal import Decimal

import pytest

from vendii.core.errors import Forbidden, InvalidTransition, ValidationFailed
from vendii.modules.listing.domain import (
    Delegation,
    QualityInput,
    acting_role,
    check_transition,
    haversine_m,
    public_point,
    quality_score,
)
from vendii.modules.search.query import (
    AttrInfo,
    AttrRange,
    SearchQuery,
    build,
    decode_cursor,
    encode_cursor,
    next_cursor,
    parse_attr_params,
)

OWNER, BROKER, STRANGER = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
LISTING = uuid.uuid4()


# --- lifecycle & permissions -------------------------------------------------------------------------

def test_lifecycle_rules():
    check_transition("draft", "active", "owner")
    check_transition("active", "expired", "system")
    check_transition("expired", "active", "owner")
    check_transition("sold", "archived", "owner")
    with pytest.raises(Forbidden):
        check_transition("pending_review", "active", "owner")      # only moderation can approve
    with pytest.raises(InvalidTransition):
        check_transition("sold", "active", "owner")
    with pytest.raises(InvalidTransition):
        check_transition("archived", "archived", "owner")


def test_delegation_scopes():
    by_listing = Delegation(OWNER, BROKER, "listing", LISTING, frozenset({"edit_listing"}))
    common = dict(listing_account_id=OWNER, managed_by_account_id=None, listing_id=LISTING)
    assert acting_role(actor_account_id=OWNER, delegations=[], permission="negotiate", **common) == "owner"
    assert acting_role(actor_account_id=BROKER, delegations=[by_listing], permission="edit_listing", **common) == "owner"
    assert acting_role(actor_account_id=BROKER, delegations=[by_listing], permission="negotiate", **common) is None
    other = {**common, "listing_id": uuid.uuid4()}
    assert acting_role(actor_account_id=BROKER, delegations=[by_listing], permission="edit_listing", **other) is None
    assert acting_role(actor_account_id=STRANGER, delegations=[by_listing], permission="edit_listing", **common) is None
    managed = {**common, "managed_by_account_id": BROKER}
    assert acting_role(actor_account_id=BROKER, delegations=[], permission="edit_listing", **managed) == "owner"
    assert acting_role(actor_account_id=BROKER, delegations=[], permission="negotiate", **managed) is None


def test_quality_score_rewards_complete_listings():
    weak = QualityInput("Flat", "", 0, False, {}, ["floor", "heating"], False, "area", False)
    strong = QualityInput("Bright 2-bedroom apartment in Blloku with balcony", "word " * 80, 12, True,
                          {"floor": 4, "heating": "central"}, ["floor", "heating"], True, "approximate", True)
    w, _ = quality_score(weak)
    s, parts = quality_score(strong)
    assert w < 15 < 90 < s <= 100
    assert parts["details"] == 20 and parts["photos"] == 35


def test_public_point_privacy():
    lat, lng = 41.3194, 19.8178   # Blloku
    p1 = public_point(LISTING, lat, lng, "approximate")
    assert p1 == public_point(LISTING, lat, lng, "approximate"), "must be stable across reads"
    assert 110 <= haversine_m((lat, lng), p1) <= 310
    assert public_point(LISTING, lat, lng, "exact") == (lat, lng)
    spread = {public_point(uuid.uuid4(), lat, lng, "approximate") for _ in range(50)}
    assert len(spread) == 50, "different listings must not share an offset"


# --- search builder -------------------------------------------------------------------------------------

ATTRS = {
    "bedrooms": AttrInfo("00000000-0000-7000-8000-000000000b01", "integer"),
    "area_m2": AttrInfo("00000000-0000-7000-8000-000000000b02", "measure"),
    "furnishing": AttrInfo("00000000-0000-7000-8000-000000000b03", "enum"),
    "has_elevator": AttrInfo("00000000-0000-7000-8000-000000000b04", "boolean"),
}


def test_attr_param_parsing():
    r, o, f = parse_attr_params({"a.bedrooms": "2..4", "a.area_m2": "60..", "a.furnishing": "semi_furnished,fully_furnished",
                                 "a.has_elevator": "true", "q": "ignored"})
    assert r == {"bedrooms": AttrRange(Decimal(2), Decimal(4)), "area_m2": AttrRange(Decimal(60), None)}
    assert o == {"furnishing": ("semi_furnished", "fully_furnished")}
    assert f == {"has_elevator": True}
    with pytest.raises(ValidationFailed):
        parse_attr_params({"a.bed;drop": "1"})


def test_builder_uses_only_bind_params_for_user_input():
    evil = "'); DROP TABLE listing.listings; --"
    q = SearchQuery(country="AL", q=evil, category_path="real_estate.residential", sort="relevance",
                    options={"furnishing": (evil,)})
    built = build(q, ATTRS)
    assert evil not in built.sql
    assert built.params["q"] == evil and built.params["ov0"] == [evil]


def test_builder_rejects_unknown_or_mistyped_filters_and_bad_paths():
    with pytest.raises(ValidationFailed):
        build(SearchQuery(country="AL", ranges={"furnishing": AttrRange(Decimal(1))}), ATTRS)
    with pytest.raises(ValidationFailed):
        build(SearchQuery(country="AL", options={"nope": ("x",)}), ATTRS)
    with pytest.raises(ValidationFailed):
        build(SearchQuery(country="AL", category_path="real_estate'; --"), ATTRS)
    with pytest.raises(ValidationFailed):
        build(SearchQuery(country="AL", sort="distance"), ATTRS)
    with pytest.raises(ValidationFailed):
        build(SearchQuery(country="AL", limit=500), ATTRS)


def test_keyset_cursor_roundtrip():
    q = SearchQuery(country="AL", sort="price_asc", limit=2)
    built = build(q, ATTRS)
    rows = [{"_k0": 100, "_k1": "a"}, {"_k0": 200, "_k1": "b"}, {"_k0": 300, "_k1": "c"}]
    cur = next_cursor(rows, built, q)
    assert decode_cursor(cur) == [200, "b"]
    page2 = build(SearchQuery(country="AL", sort="price_asc", limit=2, cursor=cur), ATTRS)
    assert "d.price_eur_minor > CAST(:k0 AS bigint)" in page2.sql and page2.params["k1"] == "b"
    assert next_cursor(rows[:2], built, q) is None
    with pytest.raises(ValidationFailed):
        build(SearchQuery(country="AL", sort="price_asc", cursor=encode_cursor([1])), ATTRS)


def test_relevance_uses_bounded_offset():
    q = SearchQuery(country="AL", q="blloku", limit=24, cursor=encode_cursor([24]))
    built = build(q, ATTRS)
    assert built.sql.endswith("OFFSET 24")
    with pytest.raises(ValidationFailed):
        build(SearchQuery(country="AL", cursor=encode_cursor([5000])), ATTRS)


# --- run the generated SQL on a real PostgreSQL (vanilla schema built by tests/sql/run_vanilla.sh) ---------

PG_DB = os.environ.get("VENDII_SQLTEST_DB", "vendii_sqltest")


def _literal(v: object) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float, Decimal)):
        return str(v)
    if isinstance(v, (list, tuple)):
        return "ARRAY[" + ",".join(_literal(x) for x in v) + "]::text[]"
    if isinstance(v, (datetime, date, uuid.UUID)):
        v = str(v)
    return "'" + str(v).replace("'", "''") + "'"


def _render(sql: str, params: dict) -> str:
    return re.sub(r"(?<![:\w]):(\w+)(?!:)", lambda m: _literal(params[m.group(1)]), sql)


def _psql(sql: str) -> subprocess.CompletedProcess[str]:
    cmd = ["psql", "-v", "ON_ERROR_STOP=1", "-tA", "-d", PG_DB, "-c", sql]
    if os.geteuid() == 0:
        cmd = ["su", "postgres", "-c", " ".join(map(_shq, cmd))]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30, check=False)


def _shq(s: str) -> str:
    return "'" + s.replace("'", "'\"'\"'") + "'"


pg_available = shutil.which("psql") is not None and _psql("select 1").returncode == 0 if shutil.which("psql") else False


@pytest.mark.skipif(not pg_available, reason="needs the vanilla test database (tests/sql/run_vanilla.sh)")
@pytest.mark.parametrize("sort", ["relevance", "newest", "price_asc", "price_desc"])
def test_generated_sql_executes_on_postgres(sort):
    q = SearchQuery(country="AL", q="apartament bllok", sector="real_estate", category_path="real_estate.residential",
                    transaction_type="sale", location_path="al.tirana", price_min_eur=1, price_max_eur=10**12,
                    ranges={"bedrooms": AttrRange(Decimal(1), Decimal(4))}, options={"furnishing": ("fully_furnished",)},
                    flags={"has_elevator": True}, sort=sort)
    first = build(q, ATTRS)
    for sql in (first.sql, first.count_sql):
        res = _psql(_render(sql, first.params))
        assert res.returncode == 0, res.stderr
    if first.keyset:
        last_id = str(uuid.uuid4())
        values = [1, "2026-12-01T10:00:00+00:00", last_id] if sort == "newest" else [150_000_00, last_id]
        page = build(SearchQuery(**{**q.__dict__, "cursor": encode_cursor(values)}), ATTRS)
        res = _psql(_render(page.sql, page.params))
        assert res.returncode == 0, res.stderr


def test_vehicles_search_leaves_daily_rentals_to_the_rental_search():
    plain = build(SearchQuery(country="AL", sector="vehicles"), ATTRS).sql
    assert "d.transaction_type <> 'rent_short'" in plain
    asked = build(SearchQuery(country="AL", sector="vehicles", transaction_type="rent_short"), ATTRS).sql
    assert "<> 'rent_short'" not in asked
    homes = build(SearchQuery(country="AL", sector="real_estate"), ATTRS).sql
    assert "<> 'rent_short'" not in homes


def test_homes_search_leaves_stays_to_vendii_go():
    """Places booked by the night with rooms set up are found in Stays, not again in the homes search."""
    sql = build(SearchQuery(country="AL", sector="real_estate"), ATTRS).sql
    assert "stay_room_types" in sql
    asked = build(SearchQuery(country="AL", sector="real_estate", transaction_type="rent_short"), ATTRS).sql
    assert "stay_room_types" not in asked
    assert "stay_room_types" not in build(SearchQuery(country="AL", sector="vehicles"), ATTRS).sql
