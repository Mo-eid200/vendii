"""Promotions: what a seller can buy for a listing, the order, the payment, and the boosts it creates."""

from __future__ import annotations

import json
import uuid
from typing import TYPE_CHECKING, Any

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from vendii.core.outbox import emit
from vendii.core.platform_settings import launch_discount, setting, setting_int
from vendii.modules.billing import vat
from vendii.modules.promotions import payments, pricing
from vendii.modules.promotions.service_sql import PROMO_JSON_SQL

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncConnection

    from vendii.config import Settings



def _loc(v: dict[str, str] | None, locale: str) -> str:
    v = v or {}
    return v.get(locale) or v.get("en") or next(iter(v.values()), "")


async def _owned_listing(conn: AsyncConnection, ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any]:
    account_id = ctx.actor.require_account()
    row = await db.fetch_one(
        conn, "SELECT id, public_code, title, account_id, status, country_code, sector_key, price_amount, price_currency "
              "FROM listing.listings WHERE id = :id AND deleted_at IS NULL", {"id": listing_id})
    if row is None:
        raise NotFound("listing not found")
    if row["account_id"] != account_id:
        raise Forbidden("you can only promote your own listings")
    from vendii.modules.listing.service import require_handler

    await require_handler(conn, ctx, listing_id)
    if row["status"] not in {"active", "under_offer", "reserved"}:
        raise ValidationFailed("only live listings can be promoted", code="listing_not_live")
    return row


async def save_pick(ctx: RequestContext, listing_id: uuid.UUID, pick: dict[str, Any] | None) -> dict[str, Any]:
    """Keep the promotion picked while posting, so it can be bought once the listing is live (after a review)."""
    account_id = ctx.actor.require_account()
    if pick is not None and any(len(k) > 40 or len(v) > 6 for k, v in pick.get("ribbons", {}).items()):
        raise ValidationFailed("unknown ribbon", code="bad_pick")
    from vendii.modules.listing.service import require_handler

    async with db.transaction(ctx) as conn:
        await require_handler(conn, ctx, listing_id)
        n = await db.execute(
            conn, "UPDATE listing.listings SET promotion_pick = CAST(:p AS jsonb) WHERE id = :id AND account_id = :a "
                  "AND deleted_at IS NULL AND status NOT IN ('archived','sold','rented')",
            {"p": json.dumps(pick) if pick is not None else None, "id": listing_id, "a": account_id})
    if not n:
        raise NotFound("listing not found")
    return {"listing_id": listing_id, "pick": pick}


async def _load(conn: AsyncConnection, country: str) -> tuple[dict[str, pricing.Product], list[pricing.Price],
                                                              dict[str, int], list[dict[str, Any]], list[dict[str, Any]]]:
    prows = await db.fetch_all(conn, "SELECT * FROM ads.products WHERE is_active ORDER BY sort_order")
    drows = await db.fetch_all(conn, "SELECT key, hours, label_i18n FROM ads.durations WHERE is_active ORDER BY sort_order")
    price_rows = await db.fetch_all(
        conn, "SELECT product_key, duration_key, sector_key, amount, currency FROM ads.product_prices "
              "WHERE country_code = :c AND active_from <= now() AND (active_to IS NULL OR active_to > now())",
        {"c": country})
    products = {r["key"]: pricing.Product(r["key"], r["kind"], r["level"], tuple(r["allowed_durations"] or ()))
                for r in prows}
    prices = [pricing.Price(r["product_key"], r["duration_key"], r["sector_key"], int(r["amount"]), r["currency"])
              for r in price_rows]
    return products, prices, {r["key"]: int(r["hours"]) for r in drows}, prows, drows


async def _offer(conn: AsyncConnection, loc: str, country: str, sector: str) -> dict[str, Any]:
    """Options with prices per duration for one sector, the rules and the launch offer."""
    _products, prices, _hours, prows, drows = await _load(conn, country)
    max_ribbons = await setting_int(conn, "promotions.max_ribbons", 2)
    flash_pct = await setting_int(conn, "promotions.flash_min_discount_pct", 5)
    launch = await launch_discount(conn, "promotions")
    terms = await vat.terms(conn)   # prices are stored net; customers see them with VAT (consumer law)
    items = []
    currency = None
    for r in prows:
        row_prices = {}
        for d in drows:
            pr = pricing.best_price(prices, r["key"], d["key"], sector)
            if pr and (not r["allowed_durations"] or d["key"] in r["allowed_durations"]):
                row_prices[d["key"]] = vat.charge(pr.amount, terms).gross
                currency = currency or pr.currency
        if not row_prices:
            continue
        items.append({"key": r["key"], "kind": r["kind"], "level": r["level"], "tone": r["tone"],
                      "name": _loc(r["name_i18n"], loc), "description": _loc(r["description_i18n"], loc),
                      "ribbon": _loc(r["ribbon_i18n"], loc), "benefits": list(r["benefits"]), "prices": row_prices,
                      "channels": list(r.get("channels") or []), "includes": _loc_list(r.get("includes_i18n"), loc)})
    return {
        "currency": currency,
        "durations": [{"key": d["key"], "hours": d["hours"], "label": _loc(d["label_i18n"], loc)} for d in drows],
        "products": items,
        "rules": {"max_ribbons": max_ribbons, "flash_min_discount_pct": flash_pct, "bundle_discount_pct": 10},
        "launch": launch,
        "vat": {"pct": terms.pct, "prices_include_vat": True},
    }


async def catalog(ctx: RequestContext, listing_id: uuid.UUID) -> dict[str, Any]:
    """Everything the promote page needs: options, prices per duration, what is already running."""
    async with db.transaction(ctx) as conn:
        listing = await _owned_listing(conn, ctx, listing_id)
        offer = await _offer(conn, ctx.actor.locale, listing["country_code"], listing["sector_key"])
        active = await db.fetch_all(
            conn, "SELECT b.product_key, b.kind, upper(b.period) AS until FROM ads.boosts b WHERE b.listing_id = :id "
                  "AND b.status = 'active' AND upper(b.period) > now() ORDER BY b.kind, b.level DESC NULLS LAST",
            {"id": listing_id})
        # The listing's own search card, so the page can preview it with the options the seller picks.
        card = await db.fetch_val(conn, "SELECT card FROM search.listing_documents WHERE listing_id = :id", {"id": listing_id})
        pick = await db.fetch_val(conn, "SELECT promotion_pick FROM listing.listings WHERE id = :id", {"id": listing_id})
    return {
        "pick": pick,   # picked while posting (the listing waited for review); the page starts from it
        "payments_open": await _payments_open(ctx),
        "listing": {"id": listing["id"], "code": listing["public_code"], "title": listing["title"],
                    "price_amount": listing["price_amount"], "price_currency": listing["price_currency"]},
        **offer,
        "active": [dict(a) for a in active],
        "card": card,
    }


async def offer_for_sector(ctx: RequestContext, sector: str) -> dict[str, Any]:
    """The same options before a listing exists (chosen while posting, bought once it is live)."""
    async with db.read_only() as conn:
        if not await db.fetch_val(conn, "SELECT 1 FROM catalog.sectors WHERE key = :k", {"k": sector}):
            raise NotFound("unknown sector")
        offer = await _offer(conn, ctx.actor.locale, ctx.country, sector)
    return {"payments_open": await _payments_open(ctx), "listing": None, **offer, "active": [], "card": None}


async def _payments_open(ctx: RequestContext) -> bool:
    from vendii.config import get_settings

    async with db.read_only() as conn:
        provider = str(await setting(conn, "payments.provider", "test"))
    return await payments.payments_open(get_settings(), provider, ctx.actor)


async def quote_for_sector(ctx: RequestContext, sector: str, price_amount: int | None, price_currency: str | None,
                           items: list[dict[str, Any]]) -> dict[str, Any]:
    async with db.read_only() as conn:
        listing = {"country_code": ctx.country, "sector_key": sector, "price_amount": price_amount,
                   "price_currency": price_currency}
        return _quote_out(await _quote(conn, listing, items))


async def _quote(conn: AsyncConnection, listing: dict[str, Any], items: list[dict[str, Any]]) -> pricing.Quote:
    products, prices, hours, _p, _d = await _load(conn, listing["country_code"])
    wanted = [pricing.Wanted(i["product_key"], i["duration_key"], i.get("flash_price")) for i in items]
    launch = await launch_discount(conn, "promotions")
    return pricing.quote(wanted, products=products, prices=prices, hours=hours, sector=listing["sector_key"],
                         listing_price=listing["price_amount"], listing_currency=listing["price_currency"],
                         max_ribbons=await setting_int(conn, "promotions.max_ribbons", 2),
                         flash_min_discount_pct=await setting_int(conn, "promotions.flash_min_discount_pct", 5),
                         launch_pct=launch["pct"],
                         allow_stacking=str(await setting(conn, "promotions.allow_discount_stacking", False)).lower() == "true")


def _loc_list(v: dict[str, list[str]] | None, locale: str) -> list[str]:
    v = v or {}
    return v.get(locale) or v.get("en") or next(iter(v.values()), [])


def _quote_out(q: pricing.Quote, v: vat.Vat | None = None) -> dict[str, Any]:
    """Net amounts (as priced) plus what the customer pays with VAT."""
    c = vat.charge(q.total, v or vat.Vat(0, False))
    return {"currency": q.currency, "subtotal": q.subtotal, "discount": q.discount, "total": q.total,
            "net": c.net, "vat_pct": v.pct if v else 0, "vat": c.vat, "to_pay": c.gross,
            "lines": [{"product_key": ln.product_key, "kind": ln.kind, "duration_key": ln.duration_key,
                       "hours": ln.hours, "amount": ln.amount} for ln in q.lines]}


async def quote(ctx: RequestContext, listing_id: uuid.UUID, items: list[dict[str, Any]]) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        listing = await _owned_listing(conn, ctx, listing_id)
        return _quote_out(await _quote(conn, listing, items), await vat.terms(conn))


async def checkout(settings: Settings, ctx: RequestContext, listing_id: uuid.UUID, items: list[dict[str, Any]],
                   locale: str) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        listing = await _owned_listing(conn, ctx, listing_id)
        q = await _quote(conn, listing, items)
        order = await db.fetch_one(
            conn, "INSERT INTO ads.orders (account_id, user_id, listing_id, country_code, currency, subtotal, discount, total) "
                  "VALUES (:a, :u, :l, :c, :cur, :s, :d, :t) RETURNING *",
            {"a": listing["account_id"], "u": ctx.actor.user_id, "l": listing_id, "c": listing["country_code"],
             "cur": q.currency, "s": q.subtotal, "d": q.discount, "t": q.total})
        assert order is not None
        for ln in q.lines:
            await db.execute(conn, "INSERT INTO ads.order_items (order_id, product_key, duration_key, hours, amount, options) "
                                   "VALUES (:o, :p, :d, :h, :a, CAST(:opt AS jsonb))",
                             {"o": order["id"], "p": ln.product_key, "d": ln.duration_key, "h": ln.hours, "a": ln.amount,
                              "opt": json.dumps(ln.options)})
        # The saved pick has become an order: the approval reminder and the page stop offering it again.
        await db.execute(conn, "UPDATE listing.listings SET promotion_pick = NULL WHERE id = :id AND promotion_pick IS NOT NULL",
                         {"id": listing_id})
        await emit(conn, ctx, event_type="promotion.order_created", aggregate_type="ad_order", aggregate_id=order["id"],
                   payload={"listing_id": str(listing_id), "total": q.total, "currency": q.currency})
        if q.total == 0:  # fully discounted or free campaign
            await _capture(conn, order["id"], provider_ref=None)
            return {"order_id": order["id"], "code": order["public_code"], "status": "paid", "redirect_url": None}
        terms = await vat.terms(conn)
        c = vat.charge(q.total, terms)
        provider = str(await setting(conn, "payments.provider", "test"))
        base = f"{settings.public_web_url.rstrip('/')}/{locale}/account/listings/{listing_id}/promote"
        started = await payments.start(settings, provider, actor=ctx.actor, order={**dict(order), "total": c.gross},
                                       success_url=f"{base}?paid={order['public_code']}",
                                       cancel_url=f"{base}?cancelled={order['public_code']}")
        payment = await db.fetch_one(
            conn, "INSERT INTO payment.payments (purpose, ref_type, ref_id, payer_account_id, amount, currency, provider, "
                  "provider_ref, status, idempotency_key, metadata, tax_amount) VALUES ('promotion', 'ad_order', :o, :a, :t, "
                  ":cur, :p, :ref, 'pending', :idem, CAST(:meta AS jsonb), :tax) RETURNING id",
            {"o": order["id"], "a": listing["account_id"], "t": c.gross, "cur": q.currency, "p": started.provider,
             "ref": started.provider_ref, "idem": f"ad-order-{order['id']}", "tax": c.vat,
             "meta": json.dumps({"order_code": order["public_code"], **c.meta(terms)})})
        assert payment is not None
        await db.execute(conn, "UPDATE ads.orders SET payment_id = :p WHERE id = :o", {"p": payment["id"], "o": order["id"]})
    return {"order_id": order["id"], "code": order["public_code"], "status": "pending_payment", "total": c.gross,
            "net": c.net, "vat": c.vat, "vat_pct": terms.pct, "currency": q.currency, "provider": started.provider,
            "redirect_url": started.redirect_url}


async def pay_test(settings: Settings, ctx: RequestContext, order_id: uuid.UUID) -> dict[str, Any]:
    from vendii.core.platform_settings import test_payments_allowed

    if not await test_payments_allowed(settings.is_prod, ctx.actor):
        raise payments.payments_unavailable()
    async with db.transaction(ctx) as conn:
        o = await db.fetch_one(conn, "SELECT o.*, p.provider FROM ads.orders o LEFT JOIN payment.payments p ON p.id = o.payment_id "
                                     "WHERE o.id = :id FOR UPDATE OF o", {"id": order_id})
        if o is None or o["account_id"] != ctx.actor.account_id:
            raise NotFound("order not found")
        if o["provider"] != "test":
            raise Conflict("this order is paid by card", code="not_test_order")
        await _capture(conn, order_id, provider_ref=f"test-{o['public_code']}")
    return {"order_id": order_id, "status": "paid"}


async def handle_stripe_webhook(settings: Settings, payload: bytes, signature_header: str) -> dict[str, str]:
    """Paid checkouts switch the purchase on; refunds and lost disputes take it back. Each event is handled once."""
    from vendii.modules.promotions import settlement

    payments.verify_stripe_signature(payload, signature_header, settings.stripe_webhook_secret.get_secret_value())
    event = json.loads(payload)
    etype = str(event.get("type") or "")
    obj = event.get("data", {}).get("object", {})
    if etype in {"charge.refunded", "charge.dispute.closed", "charge.dispute.created"}:
        return await _stripe_reversal(settings, event, obj)
    if etype not in {"checkout.session.completed", "checkout.session.async_payment_succeeded"} \
            or obj.get("payment_status") != "paid":
        return {"status": "ignored"}
    meta = obj.get("metadata", {}) or {}
    try:
        order_id = uuid.UUID(str(meta.get("order_id") or obj.get("client_reference_id")))
    except ValueError:
        return {"status": "unknown_order"}
    kind = settlement.kind_of(meta.get("kind"))
    async with db.engine().begin() as conn:
        if not await _first_time(conn, "stripe", str(event.get("id") or obj.get("id"))):
            return {"status": "duplicate"}
        o = await db.fetch_one(conn, f"SELECT t.id, coalesce((SELECT p.amount FROM payment.payments p WHERE p.id = t.payment_id), "
                                     f"t.{'amount' if kind == 'subscription' else 'total'}) AS total, t.currency "
                                     f"FROM {settlement.TABLES[kind]} t WHERE t.id = :id FOR UPDATE", {"id": order_id})
        if o is None:
            return {"status": "unknown_order"}
        if int(obj.get("amount_total") or 0) != int(o["total"]) or str(obj.get("currency", "")).upper() != o["currency"]:
            raise ValidationFailed("amount mismatch", code="amount_mismatch")
        status = await settlement.settle_paid(conn, settings, kind, order_id, provider_ref=str(obj.get("id")))
        if obj.get("payment_intent"):  # refunds and disputes arrive by payment intent
            await db.execute(conn, f"UPDATE payment.payments SET metadata = metadata || CAST(:m AS jsonb) WHERE id = "
                                   f"(SELECT payment_id FROM {settlement.TABLES[kind]} WHERE id = :id)",
                             {"id": order_id, "m": db.jsonb({"payment_intent": str(obj["payment_intent"])})})
    return {"status": status}


async def _first_time(conn: AsyncConnection, provider: str, event_id: str) -> bool:
    return bool(await db.fetch_val(conn, "INSERT INTO integrations.inbound_events (provider, event_id) VALUES (:p, :e) "
                                         "ON CONFLICT DO NOTHING RETURNING 1", {"p": provider, "e": event_id}))


async def _stripe_reversal(settings: Settings, event: dict[str, Any], obj: dict[str, Any]) -> dict[str, str]:
    """A refund or a lost dispute on a Stripe charge takes the purchase back. The charge and the dispute both name the
    payment intent, which was stored on our payment when the checkout completed."""
    from vendii.core.logging import log
    from vendii.modules.promotions import settlement

    etype = str(event.get("type"))
    if etype == "charge.dispute.created" or (etype == "charge.dispute.closed" and obj.get("status") != "lost"):
        log.warning("stripe_dispute", kind=etype, charge=obj.get("charge"), status=obj.get("status"))
        return {"status": "noted"}
    if etype == "charge.refunded" and not obj.get("refunded"):  # partial refund: the purchase keeps running
        log.warning("stripe_partial_refund", charge=obj.get("id"), amount=obj.get("amount_refunded"))
        return {"status": "partial_refund_noted"}
    intent = str(obj.get("payment_intent") or "")
    if not intent:
        return {"status": "unknown_order"}
    async with db.engine().begin() as conn:
        if not await _first_time(conn, "stripe", str(event.get("id"))):
            return {"status": "duplicate"}
        pay = await db.fetch_one(conn, "SELECT id, ref_type, ref_id FROM payment.payments WHERE provider = 'stripe' "
                                       "AND metadata->>'payment_intent' = :pi FOR UPDATE", {"pi": intent})
        if pay is None:
            return {"status": "unknown_order"}
        kind = settlement.kind_of({"ad_order": "promotion", "marketing_order": "marketing"}.get(pay["ref_type"],
                                                                                              pay["ref_type"]))
        await db.execute(conn, "UPDATE payment.payments SET status = 'refunded', metadata = metadata || CAST(:m AS jsonb) "
                               "WHERE id = :p", {"p": pay["id"], "m": db.jsonb({"reversal": etype})})
        await settlement.reverse(conn, kind, pay["ref_id"], reason=etype)
    return {"status": "reversed"}


async def handle_2checkout_ipn(settings: Settings, body: bytes) -> str:
    """2Checkout IPN: signature checked, each notification handled once, the amount re-checked against our order,
    then the order is confirmed (promotion → boosts start, banner/service → marketing desk, plan → subscription).
    A full refund or a lost chargeback takes the purchase back; money for a closed checkout is flagged for refund.
    Returns the read receipt 2Checkout expects."""
    from decimal import Decimal, InvalidOperation
    from urllib.parse import parse_qsl

    from vendii.core.logging import log
    from vendii.core.money import minor_units
    from vendii.modules.promotions import settlement

    secret = settings.twocheckout_secret_key.get_secret_value()
    items = parse_qsl(body.decode("utf-8", "replace"), keep_blank_values=True)
    payments.verify_tco_ipn(items, secret)

    def first(*keys: str) -> str:
        return payments.tco_first(items, *keys)

    receipt = payments.tco_receipt(items, secret)
    if first("TEST_ORDER") == "1" and not settings.twocheckout_test_orders:
        log.warning("tco_test_ipn_ignored", ref=first("REFNO"))
        return receipt
    status, chargeback = first("ORDERSTATUS").upper(), first("CHARGEBACK_RESOLUTION").upper()
    refno = first("REFNO") or first("ORDERNO")
    meta = payments.tco_parse_ref(first("REFNOEXT") or first("MERCHANT_ORDER_ID"))
    kind, oid = meta.get("k", "promotion"), meta.get("o")
    try:
        order_uuid = uuid.UUID(oid or "")
    except ValueError:
        return receipt
    event_id = f"{refno}:{status}:{chargeback}:{first('TOTAL_REFUNDABLE_AMOUNT')}"
    async with db.engine().begin() as conn:
        fresh = await db.fetch_val(conn, "INSERT INTO integrations.inbound_events (provider, event_id) VALUES ('2checkout', :e) "
                                         "ON CONFLICT DO NOTHING RETURNING 1", {"e": event_id})
        if not fresh:
            return receipt
        table = {"promotion": "ads.orders", "marketing": "ads.marketing_orders"}.get(kind, "payment.subscriptions")
        total_col = "amount" if table == "payment.subscriptions" else "total"
        order = await db.fetch_one(conn, f"SELECT t.id, coalesce((SELECT p.amount FROM payment.payments p "
                                         f"WHERE p.id = t.payment_id), t.{total_col}) AS total, t.currency, t.payment_id "
                                         f"FROM {table} t WHERE t.id = :id", {"id": order_uuid})
        if order is None:
            return receipt
        if chargeback in {"OPEN", "LOST", "ACCEPTED"} or status == "REFUND":
            full = (status == "REFUND" and first("REFUND_TYPE").upper() != "PARTIAL") or chargeback in {"LOST", "ACCEPTED"}
            new = "refunded" if full else "partially_refunded" if status == "REFUND" else None
            if new and order["payment_id"]:
                await db.execute(conn, "UPDATE payment.payments SET status = :s, metadata = metadata || CAST(:m AS jsonb) "
                                       "WHERE id = :p", {"s": new, "p": order["payment_id"],
                                                         "m": db.jsonb({"refno": refno, "chargeback": chargeback})})
            await emit(conn, None, event_type="payment.refunded" if status == "REFUND" else "payment.chargeback",
                       aggregate_type=kind, aggregate_id=order["id"], payload={"refno": refno, "chargeback": chargeback})
            if full:  # the money went back: so does what it bought (an open dispute only holds it)
                await settlement.reverse(conn, settlement.kind_of(kind), order["id"],
                                         reason="refund" if status == "REFUND" else f"chargeback_{chargeback.lower()}")
            return receipt
        if status != "COMPLETE":
            return receipt  # authorised, pending, cancelled before payment: nothing to start
        try:
            exp = minor_units(order["currency"])
            paid = int((Decimal(first("IPN_TOTALGENERAL") or "0") * (10 ** exp)).to_integral_value())
        except InvalidOperation:
            paid = -1
        if paid != int(order["total"]) or first("CURRENCY").upper() != order["currency"]:
            log.error("tco_amount_mismatch", order=oid, paid=paid, expected=order["total"])
            raise ValidationFailed("amount mismatch", code="amount_mismatch")
        await settlement.settle_paid(conn, settings, settlement.kind_of(kind), order["id"], provider_ref=refno)
    return receipt


async def _capture(conn: AsyncConnection, order_id: uuid.UUID, *, provider_ref: str | None) -> None:
    """Idempotent: mark paid, create boosts (renewals extend the running window), refresh the listing."""
    o = await db.fetch_one(conn, "SELECT * FROM ads.orders WHERE id = :id FOR UPDATE", {"id": order_id})
    if o is None or o["status"] == "paid":
        return
    if o["status"] != "pending_payment":
        raise Conflict("this order can no longer be paid", code="order_closed")
    await db.execute(conn, "UPDATE ads.orders SET status = 'paid', paid_at = now() WHERE id = :id", {"id": order_id})
    if o["payment_id"]:
        await db.execute(conn, "UPDATE payment.payments SET status = 'captured', provider_ref = coalesce(:ref, provider_ref) "
                               "WHERE id = :p", {"p": o["payment_id"], "ref": provider_ref})
    items = await db.fetch_all(conn, "SELECT i.*, p.kind, p.level FROM ads.order_items i JOIN ads.products p "
                                     "ON p.key = i.product_key WHERE i.order_id = :o", {"o": order_id})
    halo = False
    for it in items:
        if it["kind"] == "social":  # produced and published by the marketing desk
            from vendii.modules.marketing.service import open_listing_social

            await open_listing_social(conn, o, it)
            continue
        # Starts now (database clock, same transaction) or, for a renewal, when the running one ends.
        await db.execute(
            conn, "INSERT INTO ads.boosts (listing_id, order_item_id, product_key, kind, level, period, options) "
                  "SELECT :l, :i, :p, :k, :lv, tstzrange(st, st + make_interval(hours => :h), '[)'), CAST(:opt AS jsonb) "
                  "FROM (SELECT greatest(now(), coalesce((SELECT max(upper(period)) FROM ads.boosts WHERE listing_id = :l "
                  "AND product_key = :p AND status = 'active' AND upper(period) > now()), now())) AS st) x",
            {"l": o["listing_id"], "i": it["id"], "p": it["product_key"], "k": it["kind"], "lv": it["level"],
             "h": int(it["hours"]), "opt": json.dumps(it["options"] or {})})
        halo = halo or it["product_key"] == "halo"
    await emit(conn, None, event_type="promotion.paid", aggregate_type="ad_order", aggregate_id=order_id,
               payload={"listing_id": str(o["listing_id"]), "total": o["total"], "currency": o["currency"]})
    await refresh_listing(conn, o["listing_id"])
    if halo:  # Halo also alerts every buyer whose saved search matches (saved-search matcher)
        await emit(conn, None, event_type="listing.halo_started", aggregate_type="listing", aggregate_id=o["listing_id"])


async def refresh_listing(conn: AsyncConnection, listing_id: uuid.UUID) -> bool:
    """Recompute promotion_level from boosts active now; reindex the search card when anything changed."""
    active = await db.fetch_all(conn, "SELECT id, kind, level, upper(period) AS until FROM ads.boosts WHERE listing_id = :l "
                                      "AND status = 'active' AND period @> now()", {"l": listing_id})
    level = max((int(a["level"]) for a in active if a["kind"] == "tier" and a["level"]), default=0)
    sig = pricing.signature([(str(a["id"]), a["until"]) for a in active])
    current = await db.fetch_one(conn, "SELECT promotion_level, promo_signature FROM listing.listings WHERE id = :l",
                                 {"l": listing_id})
    if current is None or (current["promotion_level"] == level and (current["promo_signature"] or "") == sig):
        return False
    await db.execute(conn, "UPDATE listing.listings SET promotion_level = :lv, promo_signature = :s WHERE id = :l",
                     {"lv": level, "s": sig, "l": listing_id})
    await emit(conn, None, event_type="listing.promotion_changed", aggregate_type="listing", aggregate_id=listing_id,
               payload={"level": level})
    return True


async def refresh_all(conn: AsyncConnection) -> int:
    """Every minute: boosts that started or ended since the last run update their listings."""
    ids = await db.fetch_all(
        conn, "SELECT DISTINCT listing_id FROM ads.boosts WHERE status = 'active' "
              "AND (upper(period) BETWEEN now() - interval '3 hours' AND now() + interval '1 minute' "
              "OR lower(period) BETWEEN now() - interval '3 hours' AND now() + interval '1 minute') "
              "UNION SELECT id FROM listing.listings WHERE promotion_level > 0 AND NOT EXISTS ("
              "SELECT 1 FROM ads.boosts b WHERE b.listing_id = listing.listings.id AND b.status = 'active' "
              "AND b.period @> now())")
    changed = 0
    for r in ids:
        changed += await refresh_listing(conn, r["listing_id"])
    return changed


async def promo_for(conn: AsyncConnection, listing_id: uuid.UUID) -> dict[str, Any]:
    out = await db.fetch_val(conn, PROMO_JSON_SQL, {"id": listing_id})
    return dict(out or {})


async def my_orders(ctx: RequestContext, limit: int = 50) -> list[dict[str, Any]]:
    async with db.transaction(ctx) as conn:
        return await db.fetch_all(
            conn, "SELECT o.id, o.public_code, o.listing_id, l.title, o.status, o.currency, o.subtotal, o.discount, o.total, "
                  "o.created_at, o.paid_at, (SELECT jsonb_agg(jsonb_build_object('product_key', i.product_key, "
                  "'duration_key', i.duration_key, 'amount', i.amount)) FROM ads.order_items i WHERE i.order_id = o.id) AS items "
                  "FROM ads.orders o JOIN listing.listings l ON l.id = o.listing_id WHERE o.account_id = :a "
                  "ORDER BY o.created_at DESC LIMIT :n", {"a": ctx.actor.require_account(), "n": limit})
