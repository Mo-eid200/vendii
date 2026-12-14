"""listing row → indexer UPSERT → search query, on real PostgreSQL, inside one rolled-back transaction."""

from __future__ import annotations

from decimal import Decimal

import pytest

from tests.unit.test_listing_and_search import _psql, _render, pg_available
from vendii.modules.search.indexer import UPSERT_VANILLA as UPSERT
from vendii.modules.search.query import AttrInfo, AttrRange, SearchQuery, build

pytestmark = pytest.mark.skipif(not pg_available, reason="needs the vanilla test database")

LID = "00000000-0000-7000-8000-00000000aa01"

FIXTURE = f"""
INSERT INTO identity.users (id, email) VALUES ('00000000-0000-7000-8000-00000000aa10', 'idx@test.vendii');
INSERT INTO identity.accounts (id, kind, user_id, display_name) VALUES
  ('00000000-0000-7000-8000-00000000aa11', 'individual', '00000000-0000-7000-8000-00000000aa10', 'Idx Seller');
INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
  SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id, transaction_type,
  schema_version, country_code, title, description, original_locale, price_amount, price_currency, price_eur_minor,
  location_id, status, published_at, attributes)
SELECT '{LID}', '00000000-0000-7000-8000-00000000aa11', '00000000-0000-7000-8000-00000000aa10', 'owner', 'real_estate',
  c.id, 'sale', 9999, 'AL', 'Apartament me pamje nga parku', 'Kati i katërt, i rinovuar.', 'sq', 15000000, 'EUR', 15000000,
  l.id, 'active', now(), '{{"bedrooms": 2}}'
FROM catalog.categories c, geo.locations l
WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku';
INSERT INTO listing.attr_numeric SELECT '{LID}', id, 2 FROM catalog.attribute_definitions WHERE key = 'bedrooms';
INSERT INTO listing.attr_option SELECT '{LID}', id, 'fully_furnished' FROM catalog.attribute_definitions WHERE key = 'furnishing';
"""


def run_in_tx(*statements: str) -> str:
    script = "BEGIN;\n" + FIXTURE + "\n".join(statements) + "\nROLLBACK;"
    res = _psql(script)
    assert res.returncode == 0, res.stderr
    return res.stdout


def ids() -> dict[str, AttrInfo]:
    out = _psql("SELECT string_agg(key || '=' || id || '=' || data_type, ',') FROM catalog.attribute_definitions")
    return {k: AttrInfo(i, t) for k, i, t in (x.split("=") for x in out.stdout.strip().split(","))}


@pytest.mark.parametrize(
    ("query", "expect_hit"),
    [
        (SearchQuery(country="AL", q="apartament blloku"), True),           # title + location name
        (SearchQuery(country="AL", q="Bllok"), True),                         # location alias via loc names (prefix)
        (SearchQuery(country="AL", q="appartament"), True),                   # trigram typo tolerance on title
        (SearchQuery(country="AL", q="i mobiluar plotësisht"), True),        # option label (sq) via attr_option
        (SearchQuery(country="AL", q="rinovuar"), True),                      # description, accent-insensitive
        (SearchQuery(country="AL", location_path="al.tirana", ranges={"bedrooms": AttrRange(Decimal(2), Decimal(3))},
                     options={"furnishing": ("fully_furnished",)}), True),
        (SearchQuery(country="AL", ranges={"bedrooms": AttrRange(Decimal(3))}), False),
        (SearchQuery(country="AL", location_path="al.durres"), False),
        (SearchQuery(country="AL", q="tesla"), False),
    ],
)
def test_indexed_listing_is_found_by_the_right_queries(query, expect_hit):
    built = build(query, ids())
    search = f"SELECT 'HIT:' || listing_id FROM ({_render(built.sql, built.params)}) hits;"
    out = run_in_tx(_render(UPSERT, {"id": LID}) + ";", search)
    assert (f"HIT:{LID}" in out) is expect_hit, out


def test_unpublished_listing_is_not_indexed():
    out = run_in_tx(f"UPDATE listing.listings SET status = 'paused' WHERE id = '{LID}';",
                    _render(UPSERT, {"id": LID}) + ";",
                    "SELECT 'count=' || count(*) FROM search.listing_documents WHERE listing_id = '" + LID + "';")
    assert "count=0" in out


def test_card_carries_what_the_result_list_needs():
    out = run_in_tx(_render(UPSERT, {"id": LID}) + ";",
                    f"SELECT card->>'code' IS NOT NULL, card->'price'->>'amount', card->'location'->>'path', "
                    f"card->'seller'->>'name' FROM search.listing_documents WHERE listing_id = '{LID}';")
    assert "t|15000000|al.tirana.tirana.blloku|Idx Seller" in out


def test_private_attributes_stay_off_the_public_card():
    schema = '{"$defs": {"sale": {"properties": {"vin": {"type": "string", "x-pii": true}, "bedrooms": {"type": "integer"}}}}}'
    out = run_in_tx(f"INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema) SELECT id, 9998, "
                    f"'{schema}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';",
                    f"""UPDATE listing.listings SET schema_version = 9998, attributes = '{{"bedrooms": 2, "vin": "WVWZZZ1JZXW000001"}}' WHERE id = '{LID}';""",
                    _render(UPSERT, {"id": LID}) + ";",
                    f"SELECT 'attrs=' || (card->'attributes')::text FROM search.listing_documents WHERE listing_id = '{LID}';")
    assert 'attrs={"bedrooms": 2}' in out, out


@pytest.mark.parametrize("sort", ["relevance", "newest", "price_asc", "price_desc"])
def test_numbered_pages_use_an_offset_for_every_sort(sort):
    first = build(SearchQuery(country="AL", sort=sort, page=1, limit=1), ids())  # type: ignore[arg-type]
    second = build(SearchQuery(country="AL", sort=sort, page=2, limit=1), ids())  # type: ignore[arg-type]
    assert not first.keyset and not second.keyset
    assert "OFFSET" not in first.sql and second.sql.endswith("OFFSET 1")
    out = run_in_tx(_render(UPSERT, {"id": LID}) + ";",
                    f"SELECT 'P1:' || listing_id FROM ({_render(first.sql, first.params)}) a;",
                    f"SELECT 'P2:' || count(*) FROM ({_render(second.sql, second.params)}) b;")
    assert f"P1:{LID}" in out


def test_page_beyond_the_limit_is_refused():
    from vendii.core.errors import ValidationFailed

    with pytest.raises(ValidationFailed):
        build(SearchQuery(country="AL", page=500, limit=24), ids())
