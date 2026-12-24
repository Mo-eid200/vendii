"""Property landing pages (/property/...), the listing's price history and the "price reduced" card field."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from tests.unit.test_listing_and_search import _psql, _render, pg_available
from vendii.core.errors import NotFound
from vendii.modules.listing.service import PRICE_HISTORY_SQL, price_timeline
from vendii.modules.search.indexer import UPSERT_VANILLA
from vendii.modules.site.landing import (
    CATS_SQL,
    DEALS_COUNT_SQL,
    PLACES_COUNT_SQL,
    PLACES_SQL,
    SITEMAP_SQL,
    STATS_SQL,
    TYPES_COUNT_SQL,
    VEHICLES,
    Cat,
    Make,
    Place,
    landing_paths,
    listing_crumbs_from,
    price_stats,
    resolve,
    type_counts,
)

ALL = frozenset({"sale", "rent_long", "rent_short"})
CATS = [
    Cat("real_estate.residential", "residential", 2, {"en": "Residential"}, ALL, leaf=False),
    Cat("real_estate.land", "land", 2, {"en": "Land"}, frozenset({"sale", "rent_long"})),
    Cat("real_estate.residential.apartments", "apartments", 3, {"en": "Apartments"}, ALL),
    Cat("real_estate.residential.rooms", "rooms", 3, {"en": "Rooms"}, frozenset({"rent_long", "rent_short"})),
]
PLACES = [
    Place("al.tirana.tirana", "tirana", "city", {"en": "Tirana", "sq": "Tiranë"}, None),
    Place("al.durres.durres", "durres", "city", {"en": "Durrës"}, None),
    Place("al.tirana.tirana.blloku", "blloku", "neighborhood", {"en": "Blloku"}, "al.tirana.tirana"),
    Place("al.tirana.tirana.21_dhjetori", "21_dhjetori", "neighborhood", {"en": "21 Dhjetori"}, "al.tirana.tirana"),
    Place("al.durres.durres.plazh", "plazh", "neighborhood", {"en": "Plazh"}, "al.durres.durres"),
]


# --- resolving URLs ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("segs", "expect"), [
    (["for-sale"], ("sale", "real_estate", None)),
    (["for-rent", "apartments"], ("rent_long", "real_estate.residential.apartments", None)),
    (["for-rent", "tirana"], ("rent_long", "real_estate", "al.tirana.tirana")),
    (["short-stay", "apartments", "tirana", "blloku"], ("rent_short", "real_estate.residential.apartments",
                                                        "al.tirana.tirana.blloku")),
    (["for-sale", "residential", "tirana", "21-dhjetori"], ("sale", "real_estate.residential",
                                                            "al.tirana.tirana.21_dhjetori")),
    (["FOR-SALE"], None),                       # deals are lower case only
    (["to-swap"], None),                        # unknown deal
    (["for-sale", "rooms"], None),              # rooms are not sold
    (["for-sale", "tirana", "apartments"], None),   # type after place: not a page
    (["for-sale", "durres", "blloku"], None),   # Blloku is in Tirana
    (["for-sale", "blloku"], None),             # an area needs its city
    (["for-sale", "apartments", "tirana", "blloku", "x"], None),
    ([], None),
])
def test_resolve(segs, expect):
    if expect is None:
        with pytest.raises(NotFound):
            resolve(segs, CATS, PLACES)
        return
    r = resolve(segs, CATS, PLACES)
    assert (r.tx, r.category_path, r.location_path) == expect
    assert r.path == "/".join(segs)  # the canonical form is the one asked for


def test_breadcrumbs_of_a_listing_link_each_level():
    crumbs = listing_crumbs_from(tx="rent_long", category_path="real_estate.residential.apartments",
                                 location_path="al.tirana.tirana.blloku.rr_x", cats=CATS, places=PLACES, locale="sq")
    assert [c["path"] for c in crumbs] == ["for-rent", "for-rent/apartments", "for-rent/apartments/tirana",
                                           "for-rent/apartments/tirana/blloku"]
    assert crumbs[2]["name"] == "Tiranë"


def test_breadcrumbs_skip_what_has_no_page():
    # a jobs listing, an unknown place, and a category that does not allow the deal
    assert listing_crumbs_from(tx="sale", category_path="jobs.it", location_path=None, cats=CATS, places=PLACES,
                               locale="en") == []
    crumbs = listing_crumbs_from(tx="sale", category_path="real_estate.residential.rooms", location_path="al.korce",
                                 cats=CATS, places=PLACES, locale="en")
    assert [c["path"] for c in crumbs] == ["for-sale"]


def test_landing_paths_roll_up_and_keep_the_indexable_ones():
    t1, t2 = datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 10, tzinfo=UTC)
    rows = [
        {"tx": "sale", "cat": "real_estate.residential.apartments", "loc": "al.tirana.tirana.blloku", "n": 2, "updated_at": t1},
        {"tx": "sale", "cat": "real_estate.residential.apartments", "loc": "al.tirana.tirana", "n": 1, "updated_at": t2},
        {"tx": "sale", "cat": "real_estate.land", "loc": "al.durres.durres", "n": 1, "updated_at": t1},
        {"tx": "swap", "cat": "real_estate.land", "loc": "al.durres.durres", "n": 9, "updated_at": t1},
    ]
    out = {p["path"]: p for p in landing_paths(rows, CATS, PLACES)}
    assert out["for-sale"]["count"] == 4 and out["for-sale"]["updated_at"] == t2
    assert out["for-sale/apartments/tirana"]["count"] == 3
    assert out["for-sale/residential/tirana"]["count"] == 3
    assert "for-sale/apartments/tirana/blloku" not in out        # 2 < 3
    assert "for-sale/land" not in out and not any(k.startswith("swap") for k in out)


def test_type_counts_add_up_children():
    rows = [{"path": "real_estate.residential.apartments", "n": 4}, {"path": "real_estate.residential.rooms", "n": 1},
            {"path": "real_estate.land", "n": 2}]
    got = type_counts(rows, CATS)
    assert got["real_estate.residential"] == 5 and got["real_estate.land"] == 2 and got["real_estate.residential.rooms"] == 1


def test_price_stats_need_enough_priced_listings():
    row = {"count": 9, "priced": 4, "price_q": [1, 2, 3], "with_area": 4, "per_m2": 10.0}
    assert price_stats(row, "sale") is None
    row = {"count": 9, "priced": 6, "price_q": [100.4, 200.6, 300.0], "with_area": 3, "per_m2": 10.0}
    assert price_stats(row, "rent_long") == {"currency": "EUR", "unit": "minor", "period": "month", "count": 6,
                                             "p25": 100, "median": 201, "p75": 300}
    row["with_area"] = 5
    assert price_stats(row, "rent_long")["per_m2_median"] == 10


def test_price_timeline():
    pub = datetime(2026, 11, 1, tzinfo=UTC)
    ch = [
        {"old_amount": 15_000_000, "new_amount": 14_000_000, "currency": "EUR", "changed_at": pub + timedelta(days=20)},
        {"old_amount": 16_000_000, "new_amount": 15_000_000, "currency": "EUR", "changed_at": pub + timedelta(days=5)},
        {"old_amount": 2_000, "new_amount": 1_800, "currency": "ALL", "changed_at": pub + timedelta(days=1)},
    ]
    t = price_timeline(pub, 14_000_000, "EUR", ch)
    assert t["listed"] == {"amount": 16_000_000, "at": pub}
    assert [(c["from"], c["to"], c["change_pct"]) for c in t["changes"]] == [(16_000_000, 15_000_000, -6.2),
                                                                             (15_000_000, 14_000_000, -6.7)]
    assert price_timeline(pub, 5, "EUR", [])["changes"] == []
    assert price_timeline(pub, None, "EUR", []) is None


# --- on PostgreSQL ------------------------------------------------------------------------------------------------

LID = "00000000-0000-7000-8000-00000000bb01"
SETUP = f"""
INSERT INTO identity.users (id, email) VALUES ('00000000-0000-7000-8000-00000000bb10', 'land@test.vendii');
INSERT INTO identity.accounts (id, kind, user_id, display_name) VALUES
  ('00000000-0000-7000-8000-00000000bb11', 'individual', '00000000-0000-7000-8000-00000000bb10', 'Land Seller');
INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
  SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id, transaction_type,
  schema_version, country_code, title, description, original_locale, price_amount, price_currency, price_eur_minor,
  location_id, status, published_at, attributes)
SELECT '{LID}', '00000000-0000-7000-8000-00000000bb11', '00000000-0000-7000-8000-00000000bb10', 'owner', 'real_estate',
  c.id, 'sale', 9999, 'AL', 'Apartament ne Bllok me ballkon', '', 'sq', 15000000, 'EUR', 15000000,
  l.id, 'active', now() - interval '10 days', '{{"area_m2": 100}}'
FROM catalog.categories c, geo.locations l
WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku';
DELETE FROM search.listing_documents;
INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id, transaction_type,
  schema_version, country_code, title, description, original_locale, price_amount, price_currency, price_eur_minor,
  price_period, location_id, status, published_at, attributes)
SELECT core.uuid_v7(), '00000000-0000-7000-8000-00000000bb11', '00000000-0000-7000-8000-00000000bb10', 'owner',
  'real_estate', c.id, 'rent_long', 9999, 'AL', 'Apartament me qira nr ' || g, '', 'sq', (40000 + g * 1000) * 100, 'EUR',
  (40000 + g * 1000) * 100, 'month', l.id, 'active', now(), jsonb_build_object('area_m2', 50 + g)
FROM catalog.categories c, geo.locations l, generate_series(1, 6) g
WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku';
INSERT INTO search.listing_documents (listing_id, country_code, sector_key, category_path, transaction_type, location_path,
  price_eur_minor, price_period, status, tsv, search_text, locales, card, group_lead)
SELECT l.id, 'AL', 'real_estate', 'real_estate.residential.apartments', 'rent_long', 'al.tirana.tirana.blloku',
       l.price_eur_minor, 'month', 'active', ''::tsvector, '', '{{sq}}', jsonb_build_object('attributes', l.attributes), true
  FROM listing.listings l WHERE l.title LIKE 'Apartament me qira nr %';
"""


def run(*statements: str) -> str:
    res = _psql("BEGIN;\n" + SETUP + "\n".join(statements) + "\nROLLBACK;")
    assert res.returncode == 0, res.stderr
    return res.stdout


@pytest.mark.skipif(not pg_available, reason="needs the vanilla test database")
def test_landing_sql_counts_and_prices():
    base = {"cc": "AL", "sector": "real_estate", "make": None, "tx": "rent_long", "cat": "real_estate.residential",
            "loc": "al.tirana.tirana"}
    out = run(
        "SELECT 'S:' || count || '|' || priced || '|' || with_area || '|' || round(per_m2) || '|' || price_q[2] FROM ("
        + _render(STATS_SQL, {**base, "periods": "month"}) + ") x;",
        "SELECT 'P:' || path || '=' || n FROM (" + _render(PLACES_COUNT_SQL, {**base, "lvl": 4}) + ") x;",
        "SELECT 'T:' || path || '=' || n FROM (" + _render(TYPES_COUNT_SQL, base) + ") x;",
        "SELECT 'D:' || tx || '=' || n FROM (" + _render(DEALS_COUNT_SQL, base) + ") x;",
        "SELECT 'M:' || tx || '|' || cat || '|' || n FROM (" + _render(SITEMAP_SQL, {"cc": "AL", "sector": "real_estate", "make": None}) + ") x;",
        "SELECT 'C:' || count(*) FROM (" + _render(CATS_SQL, {"sector": "real_estate"}) + ") x;",
        "SELECT 'L:' || count(*) FROM (" + _render(PLACES_SQL, {"cc": "AL"}) + ") x;",
    )
    # 6 monthly rents 41k..46k € with 51..56 m²
    assert "S:6|6|6|" in out and "|4350000" in out
    assert "P:al.tirana.tirana.blloku=6" in out
    assert "T:real_estate.residential.apartments=6" in out
    assert "D:rent_long=6" in out
    assert "M:rent_long|real_estate.residential.apartments|6" in out
    assert "C:0" not in out and "L:0" not in out


@pytest.mark.skipif(not pg_available, reason="needs the vanilla test database")
def test_price_cut_after_publishing_reaches_the_card_and_the_history():
    out = run(
        f"UPDATE listing.listings SET price_amount = 14000000, price_eur_minor = 14000000 WHERE id = '{LID}';",
        _render(UPSERT_VANILLA, {"id": LID}) + ";",
        f"SELECT 'DROP:' || (card->'price_drop'->>'from') FROM search.listing_documents WHERE listing_id = '{LID}';",
        "SELECT 'H:' || old_amount || '>' || new_amount FROM ("
        + _render(PRICE_HISTORY_SQL, {"id": LID, "since": datetime.now(UTC) - timedelta(days=30)}) + ") x;",
    )
    assert "DROP:15000000" in out and "H:15000000>14000000" in out


@pytest.mark.skipif(not pg_available, reason="needs the vanilla test database")
def test_price_rise_is_not_a_drop():
    out = run(
        f"UPDATE listing.listings SET price_amount = 16000000, price_eur_minor = 16000000 WHERE id = '{LID}';",
        _render(UPSERT_VANILLA, {"id": LID}) + ";",
        f"SELECT 'DROP:' || coalesce(card->>'price_drop', 'none') FROM search.listing_documents WHERE listing_id = '{LID}';",
    )
    assert "DROP:none" in out


@pytest.mark.skipif(not pg_available, reason="needs the vanilla test database")
def test_showcase_flags_reach_the_card_only_when_there_is_something():
    out = run(
        _render(UPSERT_VANILLA, {"id": LID}) + ";",
        f"SELECT 'SC0:' || coalesce(card->>'showcase', 'none') FROM search.listing_documents WHERE listing_id = '{LID}';",
        f"INSERT INTO listing.showcase (listing_id, video_url, tour_url) VALUES ('{LID}', "
        "'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'https://my.matterport.com/show/?m=SxQL3iGyoDo');",
        _render(UPSERT_VANILLA, {"id": LID}) + ";",
        f"SELECT 'SC1:' || (card->'showcase')::text FROM search.listing_documents WHERE listing_id = '{LID}';",
    )
    assert "SC0:none" in out and 'SC1:{"tour": true, "video": true}' in out


# --- vehicle landing pages -----------------------------------------------------------------------------------------

VCATS = [
    Cat("vehicles.cars", "cars", 2, {"en": "Cars"}, ALL),
    Cat("vehicles.motorcycles", "motorcycles", 2, {"en": "Motorcycles"}, ALL),
    Cat("vehicles.commercial_vehicles", "commercial_vehicles", 2, {"en": "Vans & trucks"}, frozenset({"sale"})),
]
MAKES = [Make("bmw", {"en": "BMW"}), Make("mercedes_benz", {"en": "Mercedes-Benz"})]


@pytest.mark.parametrize(("segs", "expect"), [
    (["for-sale"], ("sale", "vehicles", None, None)),
    (["for-rent", "cars"], ("rent_short", "vehicles.cars", None, None)),
    (["long-term-rent", "cars", "tirana"], ("rent_long", "vehicles.cars", None, "al.tirana.tirana")),
    (["for-sale", "cars", "bmw"], ("sale", "vehicles.cars", "bmw", None)),
    (["for-sale", "cars", "mercedes-benz", "tirana", "blloku"], ("sale", "vehicles.cars", "mercedes_benz",
                                                                  "al.tirana.tirana.blloku")),
    (["for-sale", "bmw", "durres"], ("sale", "vehicles", "bmw", "al.durres.durres")),
    (["short-stay"], None),                        # a property deal, not a vehicle one
    (["for-rent", "commercial-vehicles"], None),   # vans here are only sold
    (["for-sale", "tirana", "bmw"], None),         # make after place: not a page
    (["for-sale", "cars", "bmw", "tirana", "blloku", "x"], None),
])
def test_resolve_vehicles(segs, expect):
    if expect is None:
        with pytest.raises(NotFound):
            resolve(segs, VCATS, PLACES, MAKES, VEHICLES)
        return
    r = resolve(segs, VCATS, PLACES, MAKES, VEHICLES)
    assert (r.tx, r.category_path, r.make.slug if r.make else None, r.location_path) == expect
    assert r.path == "/".join(segs)


def test_property_urls_never_take_a_make():
    with pytest.raises(NotFound):
        resolve(["for-sale", "apartments", "bmw"], CATS, PLACES, MAKES)


def test_vehicle_listing_breadcrumbs_include_the_make():
    crumbs = listing_crumbs_from(tx="sale", category_path="vehicles.cars", location_path="al.tirana.tirana.blloku",
                                 cats=VCATS, places=PLACES, locale="en", make="bmw", makes=MAKES)
    assert [c["path"] for c in crumbs] == ["for-sale", "for-sale/cars", "for-sale/cars/bmw",
                                           "for-sale/cars/bmw/tirana", "for-sale/cars/bmw/tirana/blloku"]
    assert [c["kind"] for c in crumbs] == ["deal", "type", "make", "city", "area"]
    # an unknown make is left out, the rest stays
    crumbs = listing_crumbs_from(tx="rent_short", category_path="vehicles.cars", location_path=None, cats=VCATS,
                                 places=PLACES, locale="en", make="no_such_make", makes=MAKES)
    assert [c["path"] for c in crumbs] == ["for-rent", "for-rent/cars"]


def test_vehicle_landing_paths_count_makes():
    rows = [{"tx": "sale", "cat": "vehicles.cars", "loc": "al.tirana.tirana.blloku", "make": "bmw", "n": 3,
             "updated_at": None},
            {"tx": "sale", "cat": "vehicles.cars", "loc": "al.durres.durres", "make": "mercedes_benz", "n": 1,
             "updated_at": None}]
    paths = {p["path"]: p["count"] for p in landing_paths(rows, VCATS, PLACES, pages=VEHICLES, makes=MAKES)}
    assert paths["for-sale"] == 4 and paths["for-sale/cars"] == 4
    assert paths["for-sale/cars/bmw/tirana/blloku"] == 3 and paths["for-sale/bmw"] == 3
    assert "for-sale/cars/mercedes-benz" not in paths   # one listing is too few to index


def test_vehicle_prices_have_no_per_m2():
    row = {"priced": 6, "price_q": [100, 200, 300], "with_area": 6, "per_m2": 10}
    out = price_stats(row, "rent_short", VEHICLES)
    assert out is not None and out["period"] == "day" and "per_m2_median" not in out
