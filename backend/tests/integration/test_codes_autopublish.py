"""Readable listing codes (VH-482913) and the copy check that decides whether a listing goes live at once."""

from __future__ import annotations

import asyncio
import re
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core import db  # noqa: E402
from vendii.modules.listing.duplicates import suspected_copy  # noqa: E402

U1 = uuid.UUID("00000000-0000-7000-8000-0000000f0001")
U2 = uuid.UUID("00000000-0000-7000-8000-0000000f0002")
A1 = uuid.UUID("00000000-0000-7000-8000-0000000f0011")
A2 = uuid.UUID("00000000-0000-7000-8000-0000000f0012")
L1 = uuid.UUID("00000000-0000-7000-8000-0000000f0021")
L2 = uuid.UUID("00000000-0000-7000-8000-0000000f0022")
M1 = uuid.UUID("00000000-0000-7000-8000-0000000f0031")
M2 = uuid.UUID("00000000-0000-7000-8000-0000000f0032")


def run(coro):
    return asyncio.run(coro)


def _listing(lid: uuid.UUID, acc: uuid.UUID, user: uuid.UUID, status: str, title: str, price: int, sector: str = "real_estate",
             path: str = "real_estate.residential.apartments") -> str:
    return f"""
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, location_id, status, attributes, published_at, expires_at)
      SELECT '{lid}', '{acc}', '{user}', 'owner', '{sector}', c.id, 'sale', 9997, 'AL', '{title}', 'A flat to sell',
        'en', {price}, 'EUR', {price}, l.id, '{status}', '{{"bedrooms": 2, "area_m2": 80}}', CASE WHEN '{status}' = 'active' THEN now() END, CASE WHEN '{status}' = 'active' THEN now() + interval '30 days' END
      FROM catalog.categories c, geo.locations l WHERE c.path = '{path}' AND l.path = 'al.tirana.tirana.blloku';"""


@pytest.fixture
def s():
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    # The vanilla test database has no PostGIS; these listings carry no points, so plain stand-ins do.
    sess.run("""
      CREATE OR REPLACE FUNCTION public.st_dwithin(bytea, bytea, integer) RETURNS boolean LANGUAGE sql AS 'SELECT false';
      CREATE OR REPLACE FUNCTION public.st_distance(bytea, bytea) RETURNS double precision LANGUAGE sql AS 'SELECT NULL::float8';""")
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{U1}', 'c1@p.test'), ('{U2}', 'c2@p.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{A1}', 'individual', '{U1}', 'One', 'AL'), ('{A2}', 'individual', '{U2}', 'Two', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9997, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';""")
    yield sess
    sess.rollback()
    sess.close()


async def _code(lid: uuid.UUID) -> str:
    async with db.read_only() as conn:
        return str(await db.fetch_val(conn, "SELECT public_code FROM listing.listings WHERE id = :id", {"id": lid}))


def test_new_listings_get_a_sector_prefix_and_a_number(s) -> None:
    s.run(_listing(L1, A1, U1, "draft", "Flat in Blloku", 12000000))
    code = run(_code(L1))
    assert re.fullmatch(r"VH\d{6}", code), code
    async def check():
        async with db.read_only() as conn:
            assert await db.fetch_val(conn, "SELECT listing.new_code('vehicles') ~ '^VC[0-9]{6}$'")
            assert await db.fetch_val(conn, "SELECT listing.new_code('jobs') ~ '^VJ[0-9]{6}$'")
    run(check())


def test_a_fresh_listing_is_not_held(s) -> None:
    s.run(_listing(L1, A1, U1, "draft", "Flat in Blloku", 12000000))
    assert run(_hold(L1)) is None


def test_the_same_photo_on_another_account_holds_it(s) -> None:
    s.run(_listing(L1, A1, U1, "active", "Sunny flat near the park", 9000000))
    s.run(_listing(L2, A2, U2, "draft", "Lovely home", 15000000))
    s.run(f"""
      INSERT INTO media.assets (id, owner_account_id, uploaded_by, purpose, kind, storage_key, mime_type, bytes, status, sha256, dhash)
      VALUES ('{M1}', '{A1}', '{U1}', 'listing', 'image', 'k/1', 'image/webp', 10, 'ready', 'abc', 42),
             ('{M2}', '{A2}', '{U2}', 'listing', 'image', 'k/2', 'image/webp', 10, 'ready', 'abc', 42);
      INSERT INTO listing.listing_media (listing_id, asset_id, position, is_cover) VALUES
        ('{L1}', '{M1}', 0, true), ('{L2}', '{M2}', 0, true);""")
    hold = run(_hold(L2))
    assert hold and hold["reason"] == "photo_matches_other_account"


def test_the_very_same_details_from_another_account_hold_it(s) -> None:
    s.run(_listing(L1, A1, U1, "active", "Flat in Blloku two bedrooms", 12000000))
    s.run(_listing(L2, A2, U2, "draft", "Flat in Blloku two bedrooms", 12000000))
    hold = run(_hold(L2))
    assert hold and hold["reason"] == "details_match_other_account"


def test_same_owner_reposting_is_not_held(s) -> None:
    s.run(_listing(L1, A1, U1, "active", "Flat in Blloku two bedrooms", 12000000))
    s.run(_listing(L2, A1, U1, "draft", "Flat in Blloku two bedrooms", 12000000))
    assert run(_hold(L2)) is None


async def _hold(lid: uuid.UUID):
    async with db.read_only() as conn:
        return await suspected_copy(conn, lid)


def test_a_copied_description_holds_it(s) -> None:
    s.run(_listing(L1, A1, U1, "active", "Big flat", 9000000))
    s.run(_listing(L2, A2, U2, "draft", "Other words entirely", 15000000))
    text = "Bright apartment on the third floor with two bedrooms, a balcony facing the park and new kitchen furniture"
    s.run(f"UPDATE listing.listings SET description = '{text}' WHERE id IN ('{L1}', '{L2}');")
    hold = run(_hold(L2))
    assert hold and hold["reason"] == "description_copied"


def _make_business(s, acc: uuid.UUID) -> None:
    org = uuid.uuid4()
    s.run(f"""INSERT INTO identity.organizations (id, kind, legal_name, country_code) VALUES ('{org}', 'real_estate_agency', 'Agency {acc}', 'AL');
              UPDATE identity.accounts SET kind = 'organization', user_id = NULL, organization_id = '{org}' WHERE id = '{acc}';""")


def test_a_second_business_needs_a_plan(s) -> None:
    _make_business(s, A1)
    _make_business(s, A2)
    s.run(_listing(L1, A1, U1, "active", "Flat in Blloku two bedrooms", 12000000))
    s.run(_listing(L2, A2, U2, "draft", "Flat in Blloku two bedrooms", 12000000))
    d = run(_decide(L2))
    assert d.action == "need_plan" and run(_hold(L2)) is None


def test_a_business_may_carry_a_persons_listing_and_they_group(s) -> None:
    _make_business(s, A2)
    s.run(_listing(L1, A1, U1, "active", "Flat in Blloku two bedrooms", 12000000))
    s.run(_listing(L2, A2, U2, "draft", "Flat in Blloku two bedrooms", 12000000))
    d = run(_decide(L2))
    assert d.action == "publish" and d.group_id == L1


def test_a_person_copying_a_business_is_held(s) -> None:
    _make_business(s, A1)
    s.run(_listing(L1, A1, U1, "active", "Flat in Blloku two bedrooms", 12000000))
    s.run(_listing(L2, A2, U2, "draft", "Flat in Blloku two bedrooms", 12000000))
    hold = run(_hold(L2))
    assert hold and hold["reason"] == "details_match_other_account"


async def _decide(lid: uuid.UUID):
    from vendii.modules.listing.duplicates import decide

    async with db.read_only() as conn:
        return await decide(conn, lid)
