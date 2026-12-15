"""Buy → pay (test mode) → boosts → search card → expiry, and ad slots, on PostgreSQL."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
import uuid

import pytest
from pydantic import SecretStr

from tests.harness import pgsession

pytestmark = pytest.mark.skipif(not pgsession.available(), reason="needs the vanilla test database")

pgsession.install_stubs()

from vendii.config import Settings  # noqa: E402
from vendii.core import redis as vredis  # noqa: E402
from vendii.core.context import Actor, RequestContext  # noqa: E402
from vendii.core.errors import Forbidden, NotAvailable, ValidationFailed  # noqa: E402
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
    sess.run("UPDATE admin.settings SET value = '0' WHERE key = 'billing.vat_pct'")  # amounts below are net; VAT has its own tests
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
                     "('promotion.paid', 'listing.promotion_changed', 'listing.halo_started') ORDER BY occurred_at, id", None)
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
    with pytest.raises(NotAvailable) as e:
        run(service.pay_test(Settings.model_construct(env="prod"), me, out["order_id"]))
    assert e.value.code == "payments_unavailable"


def test_production_test_payments_stay_closed_to_customers(s) -> None:
    """Even with the owner's switch on, a customer can't mark their own order paid in production."""
    me = ctx(SELLER, SELLER_ACC)
    out = run(service.checkout(SETTINGS, me, LID, [{"product_key": "featured", "duration_key": "1d"}], "ar"))
    s.run("UPDATE admin.settings SET value = 'true' WHERE key = 'payments.allow_test_in_production'")
    with pytest.raises(NotAvailable):
        run(service.pay_test(Settings.model_construct(env="prod"), me, out["order_id"]))
    with pytest.raises(NotAvailable):
        run(service.checkout(Settings.model_construct(env="prod"), me, LID,
                             [{"product_key": "featured", "duration_key": "1d"}], "ar"))


def test_the_owner_can_open_test_payments_in_production_for_staff(s) -> None:
    me = ctx(SELLER, SELLER_ACC)
    out = run(service.checkout(SETTINGS, me, LID, [{"product_key": "featured", "duration_key": "1d"}], "ar"))
    s.run("UPDATE admin.settings SET value = 'true' WHERE key = 'payments.allow_test_in_production'")
    staff = RequestContext(actor=Actor(kind="staff", user_id=SELLER, account_id=SELLER_ACC, locale="ar",
                                       staff_permissions=frozenset({"*"})), trace_id="t", country="AL")
    assert run(service.pay_test(Settings.model_construct(env="prod"), staff, out["order_id"]))["status"] == "paid"


def test_ad_slots_return_localized_house_banners(s) -> None:
    s.run("UPDATE ads.placements SET source = 'house_then_google', google_client = 'ca-pub-1234567890123456', "
          "google_slot = '1234567890' WHERE key = 'search.inline'")
    home = run(adslots.slots(ctx(SELLER, SELLER_ACC), "home", None))
    assert home[0]["key"] == "home.between_rails" and home[0]["banners"][0]["title"] == "خلّي إعلانك في الهالة"
    assert home[0]["google"] is None
    s.run("UPDATE ads.house_banners SET is_active = false WHERE placement_key = 'search.inline'")
    search = run(adslots.slots(ctx(SELLER, SELLER_ACC), "search", "real_estate"))
    assert search[0]["banners"] == [] and search[0]["google"] == {"client": "ca-pub-1234567890123456", "slot": "1234567890"}


# ---------------------------------------------------------------- card payments: confirm once, take back on refund

STRIPE = Settings.model_construct(env="prod", stripe_secret_key=SecretStr("sk_test"),
                                  stripe_webhook_secret=SecretStr("whsec_test"), public_web_url="https://vendii.test")


def _stripe_order(s) -> dict:
    """A promotion checkout as Stripe would leave it: an order waiting for its card payment."""
    out = run(service.checkout(SETTINGS, ctx(SELLER, SELLER_ACC), LID,
                               [{"product_key": "featured", "duration_key": "1d"}], "ar"))
    s.run(f"UPDATE payment.payments SET provider = 'stripe' WHERE ref_id = '{out['order_id']}'")
    return out


def _signed(event: dict) -> tuple[bytes, str]:
    body = json.dumps(event).encode()
    ts = int(time.time())
    sig = hmac.new(b"whsec_test", f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return body, f"t={ts},v1={sig}"


def _paid_event(out: dict, event_id: str = "evt_1") -> dict:
    return {"id": event_id, "type": "checkout.session.completed", "data": {"object": {
        "id": "cs_1", "payment_status": "paid", "amount_total": out["total"], "currency": out["currency"].lower(),
        "payment_intent": "pi_1", "metadata": {"order_id": str(out["order_id"]), "kind": "promotion"}}}}


def test_stripe_webhooks_are_refused_without_a_secret(s) -> None:
    body, header = _signed({"id": "evt_x", "type": "checkout.session.completed"})
    with pytest.raises(NotAvailable) as e:
        run(service.handle_stripe_webhook(Settings.model_construct(env="prod"), body, header))
    assert e.value.code == "provider_unavailable"


def test_a_stripe_payment_is_confirmed_once_and_a_refund_takes_it_back(s) -> None:
    out = _stripe_order(s)
    body, header = _signed(_paid_event(out))
    assert run(service.handle_stripe_webhook(STRIPE, body, header)) == {"status": "captured"}
    assert run(service.handle_stripe_webhook(STRIPE, body, header)) == {"status": "duplicate"}
    assert s.query(f"SELECT count(*) AS n FROM ads.boosts WHERE listing_id = '{LID}' AND status = 'active'",
                   None)[0]["n"] == 1
    refund, rh = _signed({"id": "evt_2", "type": "charge.refunded",
                          "data": {"object": {"id": "ch_1", "refunded": True, "payment_intent": "pi_1"}}})
    assert run(service.handle_stripe_webhook(STRIPE, refund, rh)) == {"status": "reversed"}
    assert s.query(f"SELECT status FROM ads.orders WHERE id = '{out['order_id']}'", None)[0]["status"] == "refunded"
    assert s.query(f"SELECT count(*) AS n FROM ads.boosts WHERE listing_id = '{LID}' AND status = 'active'",
                   None)[0]["n"] == 0
    assert s.query(f"SELECT status FROM payment.payments WHERE ref_id = '{out['order_id']}'", None)[0]["status"] == "refunded"


def test_a_stripe_payment_with_the_wrong_amount_is_refused(s) -> None:
    out = _stripe_order(s)
    event = _paid_event(out)
    event["data"]["object"]["amount_total"] = 1
    body, header = _signed(event)
    with pytest.raises(ValidationFailed):
        run(service.handle_stripe_webhook(STRIPE, body, header))
    assert s.query(f"SELECT status FROM ads.orders WHERE id = '{out['order_id']}'", None)[0]["status"] == "pending_payment"


def test_money_for_a_closed_order_is_held_for_a_refund(s) -> None:
    out = _stripe_order(s)
    s.run(f"UPDATE ads.orders SET status = 'expired' WHERE id = '{out['order_id']}'")
    body, header = _signed(_paid_event(out))
    assert run(service.handle_stripe_webhook(STRIPE, body, header)) == {"status": "needs_refund"}
    pay = s.query(f"SELECT status, metadata->>'needs_refund' AS nr FROM payment.payments WHERE ref_id = '{out['order_id']}'",
                  None)[0]
    assert pay == {"status": "captured", "nr": "true"}
    assert s.query(f"SELECT count(*) AS n FROM ads.boosts WHERE listing_id = '{LID}'", None)[0]["n"] == 0


def _paid_order(s, provider: str = "2checkout") -> dict:
    me = ctx(SELLER, SELLER_ACC)
    out = run(service.checkout(SETTINGS, me, LID, [{"product_key": "featured", "duration_key": "1d"}], "ar"))
    run(service.pay_test(SETTINGS, me, out["order_id"]))
    s.run(f"UPDATE payment.payments SET provider = '{provider}' WHERE ref_id = '{out['order_id']}'")
    return out


def _one(s, sql: str) -> dict:
    row = s.query(sql, None)[0]
    return {k: (json.loads(v) if k in {"seller", "buyer", "lines"} and isinstance(v, str) else v) for k, v in row.items()}


async def _tick():
    from vendii.core import db
    from vendii.modules.billing import invoices

    async with db.engine().begin() as conn:
        return await invoices.tick(conn)


def test_a_paid_order_gets_one_numbered_invoice_that_adds_up(s, monkeypatch) -> None:
    from vendii.modules.billing import invoices

    monkeypatch.setattr(invoices, "email_new", lambda *a, **k: asyncio.sleep(0))
    s.run("UPDATE admin.settings SET value = '20' WHERE key = 'billing.vat_pct'")
    out = _paid_order(s)
    assert run(_tick()) == 1 and run(_tick()) == 0          # once
    inv = _one(s, f"SELECT * FROM payment.invoices WHERE ref_id = '{out['order_id']}'")
    assert inv["number"].startswith("VND-") and inv["number"].endswith("-000001") and inv["kind"] == "invoice"
    # Net prices, VAT added on top: lines − discount = net; net + VAT = what was paid.
    assert inv["subtotal"] - inv["discount"] == inv["net"] and inv["net"] + inv["vat_amount"] == inv["total"]
    assert float(inv["vat_pct"]) == 20 and inv["vat_amount"] == round(inv["net"] * 20 / 100)
    assert inv["seller"]["name"] and inv["buyer"]["name"]


def test_vat_is_added_on_top_of_net_prices_and_shown_in_customer_prices(s) -> None:
    s.run("UPDATE admin.settings SET value = '20' WHERE key = 'billing.vat_pct'")
    me = ctx(SELLER, SELLER_ACC)
    cat = run(service.catalog(me, LID))
    featured = next(p for p in cat["products"] if p["key"] == "featured")
    net = int(s.query("SELECT amount FROM ads.product_prices WHERE product_key = 'featured' AND duration_key = '1d' "
                      "AND sector_key IS NULL AND country_code = 'AL' LIMIT 1", None)[0]["amount"])
    assert featured["prices"]["1d"] == net + round(net * 0.2) and cat["vat"]["pct"] == 20
    out = run(service.checkout(SETTINGS, me, LID, [{"product_key": "featured", "duration_key": "1d"}], "ar"))
    pay = s.query(f"SELECT amount, tax_amount FROM payment.payments WHERE ref_id = '{out['order_id']}'", None)[0]
    order = s.query(f"SELECT total FROM ads.orders WHERE id = '{out['order_id']}'", None)[0]
    assert pay["amount"] == order["total"] + pay["tax_amount"] == out["total"] and pay["tax_amount"] == round(order["total"] * 0.2)


def test_a_refund_gets_a_credit_note_and_test_payments_stay_out_of_the_series(s, monkeypatch) -> None:
    from vendii.modules.billing import invoices

    monkeypatch.setattr(invoices, "email_new", lambda *a, **k: asyncio.sleep(0))
    out = _paid_order(s)
    run(_tick())
    s.run(f"UPDATE payment.payments SET status = 'refunded' WHERE ref_id = '{out['order_id']}'")
    run(_tick())
    cn = _one(s, f"SELECT * FROM payment.invoices WHERE ref_id = '{out['order_id']}' AND kind = 'credit_note'")
    inv = _one(s, f"SELECT * FROM payment.invoices WHERE ref_id = '{out['order_id']}' AND kind = 'invoice'")
    assert cn["number"].startswith("VCN-") and cn["total"] == -inv["total"] and cn["credit_for"] == inv["id"]
    test_out = _paid_order(s, provider="test")
    run(_tick())
    t = _one(s, f"SELECT number, test FROM payment.invoices WHERE ref_id = '{test_out['order_id']}'")
    assert t["test"] and t["number"].startswith("TEST-")
