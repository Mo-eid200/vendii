"""A vehicle landing page end to end on PostgreSQL: deal, type, make and place, figures, links, sitemap."""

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

USER = uuid.UUID("00000000-0000-7000-8000-0000000e1001")
ACC = uuid.UUID("00000000-0000-7000-8000-0000000e1011")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s():
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    # 6 cars for sale in Tirana: 4 BMW in Blloku, 2 Mercedes-Benz in Selitë
    sess.run(f"""
      DELETE FROM search.listing_documents;
      INSERT INTO identity.users (id, email, email_verified_at, locale) VALUES ('{USER}', 'cars@p.test', now(), 'en');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code)
        VALUES ('{ACC}', 'individual', '{USER}', 'Dritan', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9993, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'vehicles.cars';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, price_period, location_id, status, published_at, attributes)
      SELECT core.uuid_v7(), '{ACC}', '{USER}', 'owner', 'vehicles', c.id, 'sale', 9993, 'AL',
        'Car for sale number ' || g, '', 'en', (10000 + g * 1000) * 100, 'EUR', (10000 + g * 1000) * 100, NULL,
        l.id, 'active', now(),
        jsonb_build_object('make', CASE WHEN g <= 4 THEN 'bmw' ELSE 'mercedes_benz' END, 'year', 2015 + g)
        FROM catalog.categories c, geo.locations l, generate_series(1, 6) g
       WHERE c.path = 'vehicles.cars'
         AND l.path = CASE WHEN g <= 4 THEN 'al.tirana.tirana.blloku' ELSE 'al.tirana.tirana.selite' END::ltree;
      INSERT INTO search.listing_documents (listing_id, country_code, sector_key, category_path, transaction_type,
        location_path, price_eur_minor, price_period, status, tsv, search_text, locales, card, group_lead)
      SELECT l.id, 'AL', 'vehicles', 'vehicles.cars', 'sale', loc.path, l.price_eur_minor,
             NULL, 'active', ''::tsvector, '', '{{en}}', jsonb_build_object('attributes', l.attributes), true
        FROM listing.listings l JOIN geo.locations loc ON loc.id = l.location_id
       WHERE l.account_id = '{ACC}';
    """)
    yield sess
    sess.rollback()
    sess.close()


def page(path: str, locale: str = "en"):
    async def go():
        async with db.read_only() as conn:
            return await landing.landing(conn, country="AL", locale=locale, segments=path.split("/"),
                                         sector="vehicles")

    return run(go())


def test_type_and_make_pages(s):
    p = page("for-sale/cars/tirana")
    assert p["sector"] == "vehicles" and p["count"] == 6 and p["indexable"]
    assert p["stats"]["median"] == 1350000 and "per_m2_median" not in p["stats"]
    assert {m["slug"]: m["count"] for m in p["makes"]} == {"bmw": 4, "mercedes_benz": 2}
    assert p["makes"][0]["path"] == "for-sale/cars/bmw/tirana"

    bmw = page("for-sale/cars/bmw/tirana")
    assert bmw["count"] == 4 and bmw["make"]["name"] == "BMW"
    assert bmw["search"] == {"sector": "vehicles", "tx": "sale", "category": "vehicles.cars",
                             "location": "al.tirana.tirana", "a.make": "bmw"}
    assert [c["kind"] for c in bmw["breadcrumbs"]] == ["deal", "type", "make", "city"]
    assert {x["path"] for x in bmw["places"]} == {"for-sale/cars/bmw/tirana/blloku"}


def test_unknown_vehicle_pages_are_404(s):
    for path in ("short-stay", "for-sale/cars/no-such-make-x/tirana", "for-sale/tirana/bmw"):
        with pytest.raises(NotFound):
            page(path)


def test_sitemap_and_listing_breadcrumbs(s):
    async def go():
        async with db.read_only() as conn:
            paths = await landing.sitemap_landings(conn, "AL", "vehicles")
            crumbs = await landing.listing_crumbs(conn, country="AL", locale="en", tx="sale",
                                                  category_path="vehicles.cars", location_path="al.tirana.tirana.blloku",
                                                  make="bmw")
            homes = await landing.sitemap_landings(conn, "AL")
        return paths, crumbs, homes

    paths, crumbs, homes = run(go())
    got = {p["path"]: p["count"] for p in paths}
    assert got["for-sale/cars"] == 6 and got["for-sale/cars/bmw/tirana/blloku"] == 4
    assert "for-sale/cars/mercedes-benz/tirana/selite" not in got   # two cars: too few to index
    assert crumbs[-1]["path"] == "for-sale/cars/bmw/tirana/blloku"
    assert homes == []   # property pages count property only
