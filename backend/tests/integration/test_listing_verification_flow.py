"""Verified listings end to end: the owner asks (papers or a visit), staff approve or reject, the badge shows on the
listing and filters search, it ends when what was checked changes or its time runs out, and the papers stay private."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Conflict, Forbidden, NotAvailable, NotFound, ValidationFailed  # noqa: E402
from vendii.modules.listing import verification as vf  # noqa: E402
from vendii.modules.media import service as media_service  # noqa: E402
from vendii.modules.notify import service as notify_service  # noqa: E402
from vendii.modules.search.query import SearchQuery, build  # noqa: E402

SETTINGS = Settings()
SELLER, OTHER, STAFF = (uuid.UUID(f"00000000-0000-7000-8000-0000000e000{i}") for i in (1, 2, 3))
SELLER_ACC, OTHER_ACC = (uuid.UUID(f"00000000-0000-7000-8000-0000000e001{i}") for i in (1, 2))
LID = uuid.UUID("00000000-0000-7000-8000-0000000e0021")
CAR = uuid.UUID("00000000-0000-7000-8000-0000000e0022")
DOC, PHOTO, FOREIGN, LISTING_PHOTO = (uuid.UUID(f"00000000-0000-7000-8000-0000000e003{i}") for i in (1, 2, 3, 4))


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="en"), trace_id="t",
                          country="AL")


def staff(perms: set[str], countries: set[str] | None = None) -> RequestContext:
    return RequestContext(actor=Actor(kind="staff", user_id=STAFF, staff_permissions=frozenset(perms),
                                      staff_countries=frozenset(countries) if countries is not None else None),
                          trace_id="t", country="AL")


SELLER_CTX, OTHER_CTX = ctx(SELLER, SELLER_ACC), ctx(OTHER, OTHER_ACC)
MOD = staff({"listings.write"})


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def quiet(*a, **k):
        return None

    mails: list[tuple[str, str]] = []

    async def mail(conn, settings, account_id, template, params, link_path=None):
        mails.append((str(account_id), template))
        return True

    monkeypatch.setattr(vredis, "rate_limit", quiet)
    monkeypatch.setattr(notify_service, "push_realtime", quiet)
    monkeypatch.setattr(notify_service, "email_account", mail)
    monkeypatch.setattr(media_service, "signed_url", lambda settings, key, ttl=3600: f"signed://{key}?ttl={ttl}")
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.mails = mails  # type: ignore[attr-defined]
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{SELLER}', 's@v.test'), ('{OTHER}', 'o@v.test'),
        ('{STAFF}', 'staff@v.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code, handle) VALUES
        ('{SELLER_ACC}', 'individual', '{SELLER}', 'Besnik Leka', 'AL', 'besnik_vf'),
        ('{OTHER_ACC}', 'individual', '{OTHER}', 'Other Person', 'AL', NULL);
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories
         WHERE path IN ('real_estate.residential.apartments', 'vehicles.cars')
        ON CONFLICT DO NOTHING;
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, location_id, status, published_at, attributes)
      SELECT '{LID}', '{SELLER_ACC}', '{SELLER}', 'owner', 'real_estate', c.id, 'sale', 9999, 'AL', 'Flat in Blloku',
        'Nice flat', 'en', 12000000, 'EUR', 12000000, l.id, 'active', now(), '{{"area_m2": 85}}'
      FROM catalog.categories c, geo.locations l
      WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, status, attributes)
      SELECT '{CAR}', '{SELLER_ACC}', '{SELLER}', 'owner', 'vehicles', c.id, 'sale', 9999, 'AL', 'Golf 7', 'Car', 'en',
        900000, 'EUR', 900000, 'draft', '{{}}'
      FROM catalog.categories c WHERE c.path = 'vehicles.cars';
      INSERT INTO media.assets (id, owner_account_id, uploaded_by, kind, purpose, storage_key, mime_type, bytes,
                                sha256, status, is_private) VALUES
        ('{DOC}', '{SELLER_ACC}', '{SELLER}', 'document', 'verification', 'private/verification/{DOC}/a/original',
         'application/pdf', 10, repeat('a', 64), 'ready', true),
        ('{PHOTO}', '{SELLER_ACC}', '{SELLER}', 'image', 'verification', 'private/verification/{PHOTO}/b/original',
         'image/jpeg', 10, repeat('b', 64), 'ready', true),
        ('{FOREIGN}', '{OTHER_ACC}', '{OTHER}', 'document', 'verification', 'private/verification/{FOREIGN}/c/original',
         'application/pdf', 10, repeat('c', 64), 'ready', true),
        ('{LISTING_PHOTO}', '{SELLER_ACC}', '{SELLER}', 'image', 'listing', 'private/listing/{LISTING_PHOTO}/d/original',
         'image/jpeg', 10, repeat('d', 64), 'ready', false);
      INSERT INTO media.variants (asset_id, variant, storage_key, width, height, bytes) VALUES
        ('{PHOTO}', 'full_1600', 'private/verification/{PHOTO}/full_1600.webp', 1600, 1200, 10),
        ('{PHOTO}', 'thumb_320', 'private/verification/{PHOTO}/thumb_320.webp', 320, 240, 10);""")
    yield sess
    sess.rollback()
    sess.close()


def _notes(s, account: uuid.UUID) -> list[str]:
    return [r["kind"] for r in s.query(f"SELECT kind FROM notify.notifications WHERE account_id = '{account}' "
                                       f"ORDER BY created_at, kind", None)]


def _verified_ids(s) -> list[str]:
    built = build(SearchQuery(country="AL", verified=True, limit=10), {})
    where = built.sql.split("WHERE", 1)[1]
    assert "listing.verifications" in where
    return [str(r["listing_id"]) for r in s.query(
        "SELECT l.id AS listing_id FROM listing.listings l WHERE EXISTS (SELECT 1 FROM listing.verifications lv "
        "WHERE lv.listing_id = l.id AND lv.status = 'verified' AND lv.expires_at > now())", None)]


def test_request_approve_badge_and_privacy(s) -> None:
    start = run(vf.get(SETTINGS, SELLER_CTX, LID))
    assert start["eligible"] and not start["verified"] and start["current"] is None and start["attempts_left"] == 3
    with pytest.raises(Forbidden):  # only the owner (or their broker) asks
        run(vf.get(SETTINGS, OTHER_CTX, LID))
    with pytest.raises(ValidationFailed) as none:
        run(vf.request(SETTINGS, SELLER_CTX, LID, method="documents", document_asset_ids=[], note=None))
    assert none.value.code == "documents_required"
    for bad in (FOREIGN, LISTING_PHOTO):  # someone else's file, or a public listing photo
        with pytest.raises(ValidationFailed) as e:
            run(vf.request(SETTINGS, SELLER_CTX, LID, method="documents", document_asset_ids=[bad], note=None))
        assert e.value.code == "bad_media"
    with pytest.raises(NotAvailable) as car:
        run(vf.request(SETTINGS, SELLER_CTX, CAR, method="visit", document_asset_ids=[], note=None))
    assert car.value.code == "verification_real_estate_only"

    out = run(vf.request(SETTINGS, SELLER_CTX, LID, method="documents", document_asset_ids=[DOC, PHOTO, DOC],
                         note="Title deed and the latest utility bill"))
    assert out["current"]["status"] == "pending" and out["current"]["documents"] == 2
    with pytest.raises(Conflict) as dup:
        run(vf.request(SETTINGS, SELLER_CTX, LID, method="visit", document_asset_ids=[], note=None))
    assert dup.value.code == "verification_pending"

    # Staff: a reader can look, only a writer decides, and only in their countries.
    queue = run(vf.queue(SETTINGS, staff({"listings.read"}), status="pending", q=None, limit=50))
    vid = queue[0]["id"]
    assert [q["listing_id"] for q in queue] == [LID] and queue[0]["documents"] == 2
    assert run(vf.queue(SETTINGS, staff({"listings.read"}, {"XK"}), status="pending", q=None, limit=50)) == []
    with pytest.raises(Forbidden):
        run(vf.detail(SETTINGS, staff({"listings.read"}, {"XK"}), vid))
    with pytest.raises(Forbidden):
        run(vf.approve(SETTINGS, staff({"listings.read"}), vid))
    with pytest.raises(Forbidden):
        run(vf.queue(SETTINGS, staff({"billing.read"}), status="pending", q=None, limit=50))

    d = run(vf.detail(SETTINGS, MOD, vid))
    files = {f["asset_id"]: f for f in d["files"]}
    assert files[DOC]["url"] == f"signed://private/verification/{DOC}/a/original?ttl=300"
    assert files[PHOTO]["url"].startswith(f"signed://private/verification/{PHOTO}/full_1600")  # clean copy, no EXIF
    assert files[PHOTO]["thumb"].endswith("thumb_320.webp?ttl=300")
    assert s.query("SELECT 1 FROM core.audit_log WHERE action = 'listing.verification.view_documents'", None)

    ok = run(vf.approve(SETTINGS, MOD, vid, "Deed matches the cadastre"))
    assert ok["status"] == "verified" and ok["expires_at"] is not None
    with pytest.raises(Conflict):
        run(vf.approve(SETTINGS, MOD, vid))
    assert "listing_verified" in _notes(s, SELLER_ACC)
    assert (str(SELLER_ACC), "listing_verified") in s.mails
    now = run(vf.get(SETTINGS, SELLER_CTX, LID))
    assert now["verified"] and now["current"]["status"] == "verified"
    assert str(LID) in _verified_ids(s)
    with pytest.raises(Conflict) as again:
        run(vf.request(SETTINGS, SELLER_CTX, LID, method="visit", document_asset_ids=[], note=None))
    assert again.value.code == "already_verified"

    # The price can change; the size cannot without a new check.
    s.run(f"UPDATE listing.listings SET price_amount = 11500000 WHERE id = '{LID}'")
    assert run(vf.get(SETTINGS, SELLER_CTX, LID))["verified"]
    s.run(f"""UPDATE listing.listings SET attributes = '{{"area_m2": 120}}' WHERE id = '{LID}'""")
    gone = run(vf.get(SETTINGS, SELLER_CTX, LID))
    assert not gone["verified"] and gone["current"]["status"] == "expired"
    assert gone["current"]["expired_reason"] == "listing_changed"
    assert str(LID) not in _verified_ids(s)


def test_visit_reject_withdraw_limits_and_expiry(s) -> None:
    with pytest.raises(NotFound):
        run(vf.withdraw(SELLER_CTX, LID))
    run(vf.request(SETTINGS, SELLER_CTX, LID, method="visit", document_asset_ids=[], note="Weekdays after 5"))
    run(vf.withdraw(SELLER_CTX, LID))
    assert run(vf.get(SETTINGS, SELLER_CTX, LID))["current"]["status"] == "withdrawn"

    for i in range(3):
        run(vf.request(SETTINGS, SELLER_CTX, LID, method="visit", document_asset_ids=[], note=None))
        vid = run(vf.queue(SETTINGS, MOD, status="pending", q=None, limit=5))[0]["id"]
        with pytest.raises(ValidationFailed):
            run(vf.reject(MOD, vid, "  "))
        assert run(vf.reject(MOD, vid, f"Could not reach the owner ({i})"))["status"] == "rejected"
    cur = run(vf.get(SETTINGS, SELLER_CTX, LID))
    assert cur["current"]["reason"] == "Could not reach the owner (2)" and cur["attempts_left"] == 0
    assert "listing_verification_rejected" in _notes(s, SELLER_ACC)
    with pytest.raises(Conflict) as limit:
        run(vf.request(SETTINGS, SELLER_CTX, LID, method="visit", document_asset_ids=[], note=None))
    assert limit.value.code == "too_many_attempts"

    # A badge whose time ran out: the worker ends it and tells the owner.
    s.run(f"UPDATE listing.verifications SET decided_at = decided_at - interval '40 days' WHERE listing_id = '{LID}'")
    run(vf.request(SETTINGS, SELLER_CTX, LID, method="visit", document_asset_ids=[], note=None))
    vid = run(vf.queue(SETTINGS, MOD, status="pending", q=None, limit=5))[0]["id"]
    run(vf.approve(SETTINGS, MOD, vid))
    s.run(f"UPDATE listing.verifications SET expires_at = now() - interval '1 minute' WHERE id = '{vid}'")
    assert not run(vf.get(SETTINGS, SELLER_CTX, LID))["verified"]
    from vendii.core import db

    async def tick() -> int:
        async with db.transaction(MOD) as conn:
            return await vf.tick(conn)

    assert run(tick()) == 1
    row = s.query(f"SELECT status, expired_reason FROM listing.verifications WHERE id = '{vid}'", None)[0]
    assert row == {"status": "expired", "expired_reason": "time"}
    assert "listing_verification_expired" in _notes(s, SELLER_ACC)
