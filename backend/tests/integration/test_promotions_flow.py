"""Buy → pay (test mode) → boosts → search card → expiry, and ad slots, on PostgreSQL."""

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
from vendii.core.errors import Forbidden, ValidationFailed  # noqa: E402
from vendii.modules.adslots import service as adslots  # noqa: E402
from vendii.modules.promotions import service  # noqa: E402
from vendii.modules.promotions.service_sql import PROMO_JSON_SQL  # noqa: E402

SELLER = uuid.UUID("00000000-0000-7000-8000-0000000f0001")
OTHER = uuid.UUID("00000000-0000-7000-8000-0000000f0002")
SELLER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000f0011")
OTHER_ACC = uuid.UUID("00000000-0000-7000-8000-0000000f0012")
LID = uuid.UUID("00000000-0000-7000-8000-0000000f0021")
SETTINGS = Settings.model_construct(env="dev", public_web_url="https://vendii.test")


def ctx(user: uuid.UUID, account: uuid.UUID) -> RequestContext:
    return RequestContext(actor=Actor(kind="user", user_id=user, account_id=account, locale="ar"), trace_id="t",
                          country="AL")


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def s(monkeypatch):
    async def no_limit(*a, **k):
        return None

    monkeypatch.setattr(vredis, "rate_limit", no_limit)
    sess = pgsession.Session()
    pgsession.patch_db(sess)
    sess.begin()
    sess.run(f"""
      INSERT INTO identity.users (id, email) VALUES ('{SELLER}', 'seller@p.test'), ('{OTHER}', 'other@p.test');
      INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code) VALUES
        ('{SELLER_ACC}', 'individual', '{SELLER}', 'Seller', 'AL'), ('{OTHER_ACC}', 'individual', '{OTHER}', 'Other', 'AL');
      INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
        SELECT id, 9999, '{{}}', '{{}}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';
      INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
        transaction_type, schema_version, country_code, title, description, original_locale, price_amount,
        price_currency, price_eur_minor, location_id, status, published_at, attributes)
      SELECT '{LID}', '{SELLER_ACC}', '{SELLER}', 'owner', 'real_estate', c.id, 'sale', 9999, 'AL', 'Flat', 'Nice flat',
        'en', 12000000, 'EUR', 12000000, l.id, 'active', now(), '{{}}'
      FROM catalog.categories c, geo.locations l
      WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku';""")
    yield sess
    sess.rollback()
    sess.close()


def test_catalog_lists_every_option_with_prices(s) -> None:
    cat = run(service.catalog(ctx(SELLER, SELLER_ACC), LID))
    keys = {p["key"]: p for p in cat["products"]}
    assert {"featured", "premium", "top", "halo", "urgent_sale", "flash_deal"} <= set(keys)
    assert keys["halo"]["prices"]["30d"] == 4900 and keys["halo"]["name"] == "هالة VENDII"
    assert keys["social_all"]["kind"] == "social" and keys["social_all"]["channels"] == ["facebook", "instagram", "tiktok"]
    assert set(keys["social_all"]["prices"]) == {"3d", "7d", "14d", "30d"} and keys["social_all"]["includes"]
    assert cat["launch"]["pct"] == 50
    assert set(keys["flash_deal"]["prices"]) == {"1d", "3d", "7d"}
    assert cat["currency"] == "EUR" and [d["key"] for d in cat["durations"]] == ["1d", "3d", "7d", "14d", "30d"]


def test_only_the_owner_can_promote(s) -> None:
    with pytest.raises(Forbidden):
        run(service.catalog(ctx(OTHER, OTHER_ACC), LID))


def test_buy_pay_boost_and_expire(s) -> None:
    me = ctx(SELLER, SELLER_ACC)
    items = [{"product_key": "halo", "duration_key": "7d"}, {"product_key": "urgent_sale", "duration_key": "7d"},
             {"product_key": "flash_deal", "duration_key": "3d", "flash_price": 10_000_000}]
    q = run(service.quote(me, LID, items))
    subtotal = 1700 + 150 + 300
    assert q["subtotal"] == subtotal and q["discount"] == subtotal // 2  # the launch offer beats the 10 % bundle
    assert q["total"] == subtotal - subtotal // 2
    out = run(service.checkout(SETTINGS, me, LID, items, "ar"))
    assert out["status"] == "pending_payment" and out["provider"] == "test" and out["redirect_url"] is None
    run(service.pay_test(SETTINGS, me, out["order_id"]))
    run(service.pay_test(SETTINGS, me, out["order_id"]))  # idempotent

    row = s.query(f"SELECT promotion_level, promo_signature IS NOT NULL AS sig FROM listing.listings WHERE id = '{LID}'", None)[0]
    assert row == {"promotion_level": 4, "sig": True}
    promo = s.query(PROMO_JSON_SQL.replace("CAST(:id AS uuid)", f"'{LID}'::uuid"), None)[0]["v"]
    assert promo["tier"]["key"] == "halo" and promo["tier"]["tone"] == "halo"
    assert [r["key"] for r in promo["ribbons"]] == ["urgent_sale"]
    assert promo["flash"]["price_amount"] == 10_000_000 and promo["flash"]["original_amount"] == 12_000_000
    events = s.query("SELECT event_type FROM core.outbox_events WHERE event_type IN "
                     "('promotion.paid', 'listing.promotion_changed', 'listing.halo_started') ORDER BY occurred_at", None)
    assert [e["event_type"] for e in events] == ["promotion.paid", "listing.promotion_changed", "listing.halo_started"]

    # renewal extends the running window instead of overlapping it
    again = run(service.checkout(SETTINGS, me, LID, [{"product_key": "halo", "duration_key": "1d"}], "ar"))
    run(service.pay_test(SETTINGS, me, again["order_id"]))
    hours = s.query(f"SELECT round(extract(epoch FROM upper(period) - now()) / 3600) AS h FROM ads.boosts "
                    f"WHERE listing_id = '{LID}' AND product_key = 'halo' ORDER BY upper(period) DESC LIMIT 1", None)[0]["h"]
    assert 190 <= float(hours) <= 193

    # time passes: every boost ends → level back to 0
    s.run(f"UPDATE ads.boosts SET period = tstzrange(now() - interval '10 days', now() - interval '1 hour') "
          f"WHERE listing_id = '{LID}'")
    assert run(service.refresh_all(None)) >= 1  # type: ignore[arg-type]
    assert s.query(f"SELECT promotion_level FROM listing.listings WHERE id = '{LID}'", None)[0]["promotion_level"] == 0


def test_social_add_on_goes_to_the_marketing_desk(s) -> None:
    me = ctx(SELLER, SELLER_ACC)
    items = [{"product_key": "premium", "duration_key": "7d"}, {"product_key": "social_all", "duration_key": "7d"}]
    out = run(service.checkout(SETTINGS, me, LID, items, "ar"))
    run(service.pay_test(SETTINGS, me, out["order_id"]))
    boosts = s.query(f"SELECT product_key FROM ads.boosts WHERE listing_id = '{LID}'", None)
    assert [b["product_key"] for b in boosts] == ["premium"]
    mk = s.query(f"SELECT service_key, status, service_days, listing_id::text AS l, due_at IS NOT NULL AS due "
                 f"FROM ads.marketing_orders WHERE source_order_id = '{out['order_id']}'", None)
    assert mk == [{"service_key": "social_all", "status": "in_progress", "service_days": 7, "l": LID, "due": True}]


def test_checkout_rejects_bad_orders(s) -> None:
    with pytest.raises(ValidationFailed):
        run(service.checkout(SETTINGS, ctx(SELLER, SELLER_ACC), LID,
                             [{"product_key": "top", "duration_key": "7d"}, {"product_key": "halo", "duration_key": "7d"}], "ar"))


def test_test_payments_are_refused_in_production(s) -> None:
    me = ctx(SELLER, SELLER_ACC)
    out = run(service.checkout(SETTINGS, me, LID, [{"product_key": "featured", "duration_key": "1d"}], "ar"))
    s.run("UPDATE admin.settings SET value = 'false' WHERE key = 'payments.allow_test_in_production'")
    with pytest.raises(Forbidden):
        run(service.pay_test(Settings.model_construct(env="prod"), me, out["order_id"]))


def test_the_owner_can_open_test_payments_in_production(s) -> None:
    me = ctx(SELLER, SELLER_ACC)
    out = run(service.checkout(SETTINGS, me, LID, [{"product_key": "featured", "duration_key": "1d"}], "ar"))
    s.run("UPDATE admin.settings SET value = 'true' WHERE key = 'payments.allow_test_in_production'")
    assert run(service.pay_test(Settings.model_construct(env="prod"), me, out["order_id"]))["status"] == "paid"


def test_ad_slots_return_localized_house_banners(s) -> None:
    s.run("UPDATE ads.placements SET source = 'house_then_google', google_client = 'ca-pub-1234567890123456', "
          "google_slot = '1234567890' WHERE key = 'search.inline'")
    home = run(adslots.slots(ctx(SELLER, SELLER_ACC), "home", None))
    assert home[0]["key"] == "home.between_rails" and home[0]["banners"][0]["title"] == "خلّي إعلانك في الهالة"
    assert home[0]["google"] is None
    s.run("UPDATE ads.house_banners SET is_active = false WHERE placement_key = 'search.inline'")
    search = run(adslots.slots(ctx(SELLER, SELLER_ACC), "search", "real_estate"))
    assert search[0]["banners"] == [] and search[0]["google"] == {"client": "ca-pub-1234567890123456", "slot": "1234567890"}
