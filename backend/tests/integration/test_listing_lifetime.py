"""Listing lifetime on PostgreSQL: 30 days free, 6 months with a plan, reminder, expiry, removal, renew."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.core import db  # noqa: E402
from vendii.modules.listing import lifetime  # noqa: E402

USER = uuid.UUID("00000000-0000-7000-8000-0000000e0001")
ACC = uuid.UUID("00000000-0000-7000-8000-0000000e0011")
LID = uuid.UUID("00000000-0000-7000-8000-0000000e0021")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    sent: list[tuple[str, str]] = []

    async def fake_notify(conn, *, account_id, kind, title_key, params=None, link=None, dedupe_window_s=0):
        sent.append(("in_app", kind))

    async def fake_email(conn, settings, account_id, template, params, link_path=None):
        sent.append(("email", template))
        return True

    import vendii.config
    import vendii.modules.notify.service as notify_service

    monkeypatch.setattr(notify_service, "notify", fake_notify)
    monkeypatch.setattr(notify_service, "email_account", fake_email)
    monkeypatch.setattr(vendii.config, "get_settings", lambda: None)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{USER}', 'life@p.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{ACC}', 'individual', '{USER}', 'Owner', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9998, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, location_id, status, published_at, expires_at, attributes)
      SELECT '{LID}', '{ACC}', '{USER}', 'owner', 'real_estate', c.id, 'sale', 9998, 'AL', 'Flat', 'Nice flat',
        'en', 12000000, 'EUR', 12000000, l.id, 'active', now(), now() + interval '30 days', '{{}}'
      FROM catalog.categories c, geo.locations l
      WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku';""")
    sess.sent = sent  # type: ignore[attr-defined]
    yield sess
    sess.rollback()
    sess.close()


async def _status(sess) -> tuple[str, object]:
    async with db.read_only() as conn:
        r = await db.fetch_one(conn, "SELECT status, expiry_reminded_at FROM listing.listings WHERE id = :id", {"id": LID})
    return r["status"], r["expiry_reminded_at"]


def test_free_listings_run_30_days_and_plans_6_months(s) -> None:
    async def go():
        async with db.read_only() as conn:
            free = await lifetime.lifetime_days(conn, ACC, "real_estate")
        s.run(f"INSERT INTO payment.subscriptions (account_id, plan_key, status, current_period_start, current_period_end) "
              f"SELECT '{ACC}', key, 'active', now(), now() + interval '30 days' FROM payment.plans WHERE key = 'pro';")
        async with db.read_only() as conn:
            paid = await lifetime.lifetime_days(conn, ACC, "real_estate")
        return free, paid
    assert run(go()) == (30, 180)


def test_reminder_then_expiry_then_removal(s) -> None:
    async def tick():
        async with db.engine().begin() as conn:
            return await lifetime.tick(conn)

    s.run(f"UPDATE listing.listings SET expires_at = now() + interval '2 days' WHERE id = '{LID}';")
    run(tick())
    status, reminded = run(_status(s))
    assert status == "active" and reminded is not None
    assert ("in_app", "listing_expiring") in s.sent and ("email", "listing_expiring") in s.sent
    run(tick())  # reminded once only
    assert s.sent.count(("in_app", "listing_expiring")) == 1

    s.run(f"UPDATE listing.listings SET expires_at = now() - interval '1 minute' WHERE id = '{LID}';")
    run(tick())
    assert run(_status(s))[0] == "expired" and ("email", "listing_expired") in s.sent

    s.run(f"UPDATE listing.listings SET expires_at = now() - interval '8 days' WHERE id = '{LID}';")
    run(tick())
    assert run(_status(s))[0] == "archived"


def test_sold_listings_leave_the_site_after_15_days(s) -> None:
    async def tick():
        async with db.engine().begin() as conn:
            return await lifetime.tick(conn)

    s.run(f"UPDATE listing.listings SET status = 'sold' WHERE id = '{LID}';")
    run(tick())
    assert run(_status(s))[0] == "sold"  # still in the owner's list for now
    s.run(f"UPDATE listing.status_history SET changed_at = now() - interval '16 days' "
          f"WHERE listing_id = '{LID}' AND to_status = 'sold';")
    run(tick())
    assert run(_status(s))[0] == "archived"
    assert s.run(f"SELECT status_reason FROM listing.listings WHERE id = '{LID}'") == "sold_removed"
