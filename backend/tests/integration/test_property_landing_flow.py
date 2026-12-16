"""A property landing page end to end on PostgreSQL: resolve the URL, count, price figures, links, sitemap."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core import db  # noqa: E402
from vendii.core.errors import NotFound  # noqa: E402
from vendii.modules.site import landing  # noqa: E402

USER = uuid.UUID("00000000-0000-7000-8000-0000000e0001")
ACC = uuid.UUID("00000000-0000-7000-8000-0000000e0011")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s():
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      DELETE FROM search.listing_documents;
      INSERT INTO identity.users (id, email, email_verified_at, locale) VALUES ('{USER}', 'land@p.test', now(), 'en');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code)
        VALUES ('{ACC}', 'individual', '{USER}', 'Ana', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9994, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, price_period, location_id, status, published_at, attributes)
      SELECT core.uuid_v7(), '{ACC}', '{USER}', 'owner', 'real_estate', c.id, 'rent_long', 9994, 'AL',
        'Apartment to rent number ' || g, '', 'en', (50000 + g * 1000) * 100, 'EUR', (50000 + g * 1000) * 100, 'month',
        l.id, 'active', now(), jsonb_build_object('area_m2', 60 + g)
        FROM catalog.categories c, geo.locations l, generate_series(1, 5) g
       WHERE c.path = 'real_estate.residential.apartments'
         AND l.path = CASE WHEN g <= 3 THEN 'al.tirana.tirana.blloku' ELSE 'al.tirana.tirana.selite' END::ltree;
      INSERT INTO search.listing_documents (listing_id, country_code, sector_key, category_path, transaction_type,
        location_path, price_eur_minor, price_period, status, tsv, search_text, locales, card, group_lead)
      SELECT l.id, 'AL', 'real_estate', 'real_estate.residential.apartments', 'rent_long', loc.path, l.price_eur_minor,
             'month', 'active', ''::tsvector, '', '{{en}}', jsonb_build_object('attributes', l.attributes), true
        FROM listing.listings l JOIN geo.locations loc ON loc.id = l.location_id
       WHERE l.account_id = '{ACC}';
    """)
    yield sess
    sess.rollback()
    sess.close()


def page(path: str, locale: str = "en"):
    async def go():
        async with db.read_only() as conn:
            return await landing.landing(conn, country="AL", locale=locale, segments=path.split("/"))

    return run(go())


def test_city_page(s):
    p = page("for-rent/apartments/tirana")
    assert p["count"] == 5 and p["indexable"]
    assert p["search"] == {"sector": "real_estate", "tx": "rent_long", "category": "real_estate.residential.apartments",
                           "location": "al.tirana.tirana"}
    assert p["stats"]["median"] == 5_300_000 and p["stats"]["period"] == "month" and "per_m2_median" in p["stats"]
    assert [(x["path"], x["count"]) for x in p["places"]] == [("for-rent/apartments/tirana/blloku", 3),
                                                              ("for-rent/apartments/tirana/selite", 2)]
    assert any(t["path"] == "for-rent/residential/tirana" and t["count"] == 5 for t in p["types"])
    assert [d["deal"] for d in p["deals"]] == ["for-rent"]
    assert [c["kind"] for c in p["breadcrumbs"]] == ["deal", "type", "city"]


def test_area_page_has_few_listings_and_lists_sibling_areas(s):
    p = page("for-rent/apartments/tirana/selite")
    assert p["count"] == 2 and not p["indexable"] and p["stats"] is None
    assert {x["path"] for x in p["places"]} == {"for-rent/apartments/tirana/blloku", "for-rent/apartments/tirana/selite"}
    assert next(x for x in p["places"] if x["current"])["path"].endswith("selite")


def test_country_page_lists_cities_and_an_empty_deal_still_resolves(s):
    p = page("for-sale")
    assert p["count"] == 0 and p["places"] == [] and p["deals"][0]["deal"] == "for-sale"
    p = page("for-rent")
    assert p["places"][0]["path"] == "for-rent/tirana" and p["places"][0]["count"] == 5


def test_unknown_page_is_404(s):
    with pytest.raises(NotFound):
        page("for-sale/rooms")


def test_sitemap_and_listing_breadcrumbs(s):
    async def go():
        async with db.read_only() as conn:
            paths = await landing.sitemap_landings(conn, "AL")
            crumbs = await landing.listing_crumbs(conn, country="AL", locale="sq", tx="rent_long",
                                                  category_path="real_estate.residential.apartments",
                                                  location_path="al.tirana.tirana.blloku")
            return paths, crumbs

    paths, crumbs = run(go())
    got = {p["path"]: p["count"] for p in paths}
    assert got["for-rent"] == 5 and got["for-rent/apartments/tirana/blloku"] == 3
    assert "for-rent/apartments/tirana/selite" not in got
    assert crumbs[-1]["path"] == "for-rent/apartments/tirana/blloku" and crumbs[2]["name"] == "Tiranë"
