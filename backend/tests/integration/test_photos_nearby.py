"""Photo allowance per plan (free: 8, paid: more, never above the platform cap), one short video per listing, and nearby
places for a listing."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import db  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import QuotaExceeded  # noqa: E402
from vendii.modules.geo import nearby  # noqa: E402
from vendii.modules.listing import schemas as ls  # noqa: E402
from vendii.modules.listing import service as listing  # noqa: E402

USER = uuid.UUID("00000000-0000-7000-8000-0000000f0001")
ACC = uuid.UUID("00000000-0000-7000-8000-0000000f0011")
LID = uuid.UUID("00000000-0000-7000-8000-0000000f0031")
ASSETS = [uuid.UUID(f"00000000-0000-7000-8000-0000000f01{i:02d}") for i in range(10)]
VIDEOS = [uuid.UUID(f"00000000-0000-7000-8000-0000000f02{i:02d}") for i in range(2)]
SETTINGS = Settings.model_construct(env="dev")


def ctx() -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=USER, account_id=ACC, locale="en"), trace_id="t", country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def nothing(*a, **k):
        return None

    monkeypatch.setattr(vredis, "rate_limit", nothing)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    values = ", ".join(f"('{a}', 'image', 'listing', '{ACC}', '{USER}', 'ready', 'image/jpeg', 1000, 'k/{a}', '{a.hex}')"
                       for a in ASSETS)
    values += ", " + ", ".join(f"('{a}', 'video', 'listing', '{ACC}', '{USER}', 'ready', 'video/mp4', 1000, 'k/{a}', '{a.hex}')"
                               for a in VIDEOS)
    sess.run(f"""
      INSERT INTO identity.users (id, email, email_verified_at, locale) VALUES ('{USER}', 'photos@p.test', now(), 'en');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code)
        VALUES ('{ACC}', 'individual', '{USER}', 'Ana', 'AL');
      INSERT INTO media.assets (id, kind, purpose, owner_account_id, uploaded_by, status, mime_type, bytes, storage_key, sha256) VALUES {values};
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9995, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, location_id, status, attributes)
      SELECT '{LID}', '{ACC}', '{USER}', 'owner', 'real_estate', c.id, 'rent_long', 9995, 'AL', 'Flat near the lake',
        'Bright', 'en', 60000, 'EUR', 60000, l.id, 'draft', '{{}}'
        FROM catalog.categories c, geo.locations l WHERE c.path = 'real_estate.residential.apartments'
         AND l.country_code = 'AL' LIMIT 1;
    """)
    yield sess
    sess.rollback()
    sess.close()


@pytest.fixture
def attach(s, monkeypatch):
    """attach_media without the PostGIS-dependent row loader (the vanilla test DB has no PostGIS)."""

    async def load(conn, listing_id, lock=False):
        return await db.fetch_one(conn, "SELECT id, account_id, status FROM listing.listings WHERE id = :id", {"id": listing_id})

    async def allowed(*a, **k):
        return None

    async def count(settings, ctx, listing_id):
        return int(s.run(f"SELECT count(*) FROM listing.listing_media WHERE listing_id = '{listing_id}'"))

    monkeypatch.setattr(listing, "_load", load)
    monkeypatch.setattr(listing, "_role", allowed)
    monkeypatch.setattr(listing, "get", count)
    return lambda ids, cover=None: run(listing.attach_media(
        SETTINGS, ctx(), LID, ls.MediaAttach(asset_ids=ids, cover_asset_id=cover or ids[0])))


def test_free_plan_allows_eight_photos(s, attach):
    async def go():
        async with db.read_only() as conn:
            return await listing.photo_allowance(conn, ACC)

    allowance = run(go())
    assert allowance["limit"] == 8 and allowance["max"] >= 8
    assert (allowance["videos"], allowance["video_seconds"]) == (1, 30)

    with pytest.raises(QuotaExceeded) as err:
        attach(ASSETS[:9])
    assert err.value.code == "photo_limit"
    assert err.value.details["limit"] == 8
    assert attach(ASSETS[:8]) == 8


def test_one_video_rides_along_after_the_photos_and_is_never_the_cover(s, attach):
    from vendii.core.errors import ValidationFailed

    # The video doesn't take a photo's place: 8 photos and the video.
    assert attach([VIDEOS[0], *ASSETS[:8]], cover=VIDEOS[0]) == 9
    rows = s.query(f"SELECT asset_id AS a, position, is_cover FROM listing.listing_media WHERE listing_id = '{LID}' "
                   "ORDER BY position", None)
    assert rows[-1]["a"] == VIDEOS[0] and not rows[-1]["is_cover"]
    assert [r["a"] for r in rows if r["is_cover"]] == [ASSETS[0]]

    with pytest.raises(ValidationFailed) as err:
        attach([ASSETS[0], *VIDEOS])
    assert err.value.code == "video_limit"


def test_plan_allowance_is_capped_by_platform(s, attach):
    s.run("UPDATE payment.plans SET entitlements = entitlements || '{\"photos_per_listing\": 500}' WHERE is_default "
          "AND audience = 'individual'")
    s.run("INSERT INTO admin.settings (key, value) VALUES ('listing.max_images', '5') "
          "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value")

    async def go():
        async with db.read_only() as conn:
            return await listing.photo_allowance(conn, ACC)

    assert run(go())["limit"] == 5
    assert attach(ASSETS[:5]) == 5
    with pytest.raises(QuotaExceeded):
        attach(ASSETS[:6])


def _postgis(s) -> bool:
    return str(s.run("SELECT count(*) FROM pg_extension WHERE extname = 'postgis'")).strip() not in {"0", ""}


def test_nearby_ranks_transport_first_and_caches(s, monkeypatch):
    if not _postgis(s):
        pytest.skip("needs PostGIS (make db-test)")
    s.run(f"UPDATE listing.listings SET public_point = ST_SetSRID(ST_MakePoint(19.8187, 41.3275), 4326)::geography "
          f"WHERE id = '{LID}'")
    calls: list[tuple[float, float]] = []

    async def fake_osm(lat, lng, radius_m, **k):
        calls.append((lat, lng))
        return [
            {"kind": "supermarket", "name": "Conad", "lat": 41.3280, "lng": 19.8190, "ref": "node/1"},
            {"kind": "bus_stop", "name": "", "lat": 41.3277, "lng": 19.8188, "ref": "node/2"},
            {"kind": "school", "name": "Shkolla 1", "lat": 41.3300, "lng": 19.8200, "ref": "way/3"},
            {"kind": "train_station", "name": "Stacioni", "lat": 41.3400, "lng": 19.8300, "ref": "node/4"},
        ]

    monkeypatch.setattr(nearby, "fetch_osm", fake_osm)
    first = run(nearby.for_listing(LID))
    kinds = [i["kind"] for i in first["items"]]
    assert kinds[0] == "bus_stop" and "train_station" in kinds and "supermarket" in kinds
    stop = first["items"][0]
    assert stop["distance_m"] < 60 and stop["walk_min"] >= 1

    again = run(nearby.for_listing(LID))
    assert again["items"] == first["items"]
    assert len(calls) == 1  # second answer came from the cache


def test_nearby_skips_other_sectors(s):
    if not _postgis(s):
        pytest.skip("needs PostGIS (make db-test)")
    s.run(f"UPDATE listing.listings SET sector_key = 'vehicles' WHERE id = '{LID}'")
    assert run(nearby.for_listing(LID)) == {"items": [], "lat": None, "lng": None}
