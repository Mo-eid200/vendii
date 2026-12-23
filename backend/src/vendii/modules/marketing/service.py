"""Marketing for businesses: banner campaigns, design and social media packages, and the marketing desk.

Flow
- A business picks a slot and a duration (or a service), pays, and the order opens a conversation with
  VENDII's marketing desk.
- A banner with the business's own artwork goes live by itself at its start date and rotates with the
  other campaigns in that slot until it ends.
- "Design it for me": the desk has 48 hours (setting) to deliver the artwork; delivering puts it live and
  tells the customer.
- Social packages are produced and published by the desk, which marks them delivered with a link.
Only business accounts can buy; anyone can read the catalogue.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from vendii.core.i18n import pick
from vendii.core.outbox import emit
from vendii.core.platform_settings import launch_discount, setting, setting_int

ORDER_COLUMNS = (
    "o.id, o.public_code, o.kind, o.plan_key, o.placement_key, o.service_key, o.with_design, o.listing_id, o.starts_at, "
    "o.ends_at, o.link_url, o.headline, o.brief, o.desktop_asset_id, o.mobile_asset_id, o.currency, o.total, o.status, "
    "o.paid_at, o.due_at, o.delivered_at, o.deliverable_url, o.last_message_at, o.staff_unread, o.customer_unread, "
    "o.created_at, o.account_id, o.banner_id, o.subtotal, o.discount, o.service_days"
)


# --- catalogue ------------------------------------------------------------------------------------------------

async def catalog(ctx: RequestContext) -> dict[str, Any]:
    loc = ctx.actor.locale
    async with db.read_only() as conn:
        places = await db.fetch_all(
            conn, "SELECT key, page, format, sizes, name_i18n, max_items FROM ads.placements WHERE sold AND is_active ORDER BY key")
        plans = await db.fetch_all(
            conn, "SELECT key, placement_key, days, price_amount, currency FROM ads.banner_plans WHERE is_active ORDER BY sort, days")
        services = await db.fetch_all(
            conn, "SELECT key, kind, name_i18n, description_i18n, includes_i18n, channels, price_amount, currency, delivery_hours "
                  "FROM ads.marketing_services WHERE is_active ORDER BY sort")
        is_business = bool(ctx.actor.account_id and await db.fetch_val(
            conn, "SELECT kind = 'organization' FROM identity.accounts WHERE id = :a", {"a": ctx.actor.account_id}))
        design_hours = await setting_int(conn, "marketing.design_hours", 48, lo=1, hi=720)
        tiers = await db.fetch_all(conn, "SELECT service_key, days, price_amount, currency FROM ads.marketing_service_prices "
                                         "WHERE is_active ORDER BY service_key, days")
        launch = await launch_discount(conn, "marketing")
        from vendii.modules.billing import vat

        terms = await vat.terms(conn)

    def g(amount: Any) -> int:    # stored net; customers see prices with VAT (consumer law)
        return vat.charge(int(amount), terms).gross

    by_service: dict[str, list[dict[str, Any]]] = {}
    for t in tiers:
        by_service.setdefault(t["service_key"], []).append({"days": t["days"], "price": g(t["price_amount"]), "currency": t["currency"]})
    by_place: dict[str, list[dict[str, Any]]] = {}
    for p in plans:
        by_place.setdefault(p["placement_key"], []).append(
            {"key": p["key"], "days": p["days"], "price": g(p["price_amount"]), "currency": p["currency"]})
    order = ["home.after_homes", "home.after_vehicles", "search.top", "search.inline", "listing.sidebar", "listing.below_details"]
    placements = sorted(
        ({"key": p["key"], "page": p["page"], "format": p["format"], "sizes": p["sizes"], "name": pick(p["name_i18n"], loc),
          "rotation": p["max_items"], "plans": by_place.get(p["key"], [])} for p in places if by_place.get(p["key"])),
        key=lambda x: order.index(x["key"]) if x["key"] in order else 99)
    return {
        "placements": placements,
        "services": [{"key": s["key"], "kind": s["kind"], "name": pick(s["name_i18n"], loc),
                      "description": pick(s["description_i18n"], loc), "includes": _pick_list(s["includes_i18n"], loc),
                      "channels": s["channels"], "price": g(s["price_amount"]), "currency": s["currency"],
                      "delivery_hours": s["delivery_hours"], "durations": by_service.get(s["key"], [])} for s in services],
        "design_hours": design_hours,
        "launch": launch,
        "vat": {"pct": terms.pct, "prices_include_vat": True},
        "can_order": is_business,
    }


def _pick_list(v: dict[str, list[str]] | None, locale: str) -> list[str]:
    v = v or {}
    return v.get(locale) or v.get("en") or next(iter(v.values()), [])


# --- ordering -------------------------------------------------------------------------------------------------

async def _business_account(conn: AsyncConnection, ctx: RequestContext) -> dict[str, Any]:
    account_id = ctx.actor.require_account()
    acc = await db.fetch_one(conn, "SELECT id, kind, country_code, display_name FROM identity.accounts WHERE id = :a",
                             {"a": account_id})
    if acc is None or acc["kind"] != "organization":
        raise Forbidden("advertising is for business accounts: switch to your business first", code="business_only")
    return acc


async def _check_asset(conn: AsyncConnection, account_id: uuid.UUID, asset_id: uuid.UUID | None) -> None:
    if asset_id is None:
        return
    a = await db.fetch_one(conn, "SELECT owner_account_id, purpose, kind, status FROM media.assets WHERE id = :id",
                           {"id": asset_id})
    if a is None or a["owner_account_id"] != account_id:
        raise NotFound("image not found", code="asset_not_found")
    if a["kind"] != "image" or a["status"] == "rejected":
        raise ValidationFailed("that file can't be used as a banner", code="asset_unusable")


async def create_order(settings: Settings, ctx: RequestContext, body: dict[str, Any], locale: str) -> dict[str, Any]:
    from vendii.modules.promotions import payments

    kind = body["kind"]
    async with db.transaction(ctx) as conn:
        acc = await _business_account(conn, ctx)
        total, currency, label = 0, "EUR", "VENDII marketing"
        row: dict[str, Any] = {"a": acc["id"], "u": ctx.actor.user_id, "kind": kind, "plan": None, "place": None,
                               "service": None, "design": False, "listing": body.get("listing_id"), "start": None,
                               "end": None, "link": body.get("link_url"), "headline": body.get("headline"),
                               "brief": body.get("brief"), "desk": body.get("desktop_asset_id"),
                               "mob": body.get("mobile_asset_id"), "days": None}
        if body.get("listing_id") and not await db.fetch_val(
                conn, "SELECT 1 FROM listing.listings WHERE id = :l AND account_id = :a AND deleted_at IS NULL",
                {"l": body["listing_id"], "a": acc["id"]}):
            raise NotFound("listing not found")

        if kind == "banner":
            plan = await db.fetch_one(conn, "SELECT * FROM ads.banner_plans WHERE key = :k AND is_active", {"k": body.get("plan_key")})
            if plan is None:
                raise ValidationFailed("choose a slot and a duration", code="plan_unknown")
            start = body.get("starts_at")  # empty = as soon as it is paid (or designed)
            if start is not None and start <= datetime.now(UTC) + timedelta(minutes=5):
                start = None
            if start is not None and start > datetime.now(UTC) + timedelta(days=90):
                raise ValidationFailed("campaigns can be booked up to 90 days ahead", code="start_too_far")
            design = bool(body.get("with_design"))
            if not design:
                if not body.get("desktop_asset_id"):
                    raise ValidationFailed("upload your banner, or ask us to design it", code="creative_required")
                if not body.get("link_url"):
                    raise ValidationFailed("where should the banner lead?", code="link_required")
            await _check_asset(conn, acc["id"], body.get("desktop_asset_id"))
            await _check_asset(conn, acc["id"], body.get("mobile_asset_id"))
            total, currency = int(plan["price_amount"]), plan["currency"]
            if design:
                total += int(await db.fetch_val(conn, "SELECT price_amount FROM ads.marketing_services WHERE key = 'banner_design'") or 0)
            row.update(plan=plan["key"], place=plan["placement_key"], design=design, start=start,
                       end=start + timedelta(days=int(plan["days"])) if start else None)
            label = f"VENDII banner · {plan['placement_key']} · {plan['days']} days"
        elif kind == "service":
            svc = await db.fetch_one(conn, "SELECT * FROM ads.marketing_services WHERE key = :k AND is_active",
                                     {"k": body.get("service_key")})
            if svc is None:
                raise ValidationFailed("choose a package", code="service_unknown")
            total, currency = int(svc["price_amount"]), svc["currency"]
            durations = await db.fetch_all(conn, "SELECT days, price_amount, currency FROM ads.marketing_service_prices "
                                                 "WHERE service_key = :k AND is_active", {"k": svc["key"]})
            if durations:  # social packages are sold per duration
                pick_d = next((d for d in durations if int(d["days"]) == int(body.get("service_days") or 0)), None)
                if pick_d is None:
                    raise ValidationFailed("choose how long the campaign runs", code="duration_required")
                total, currency = int(pick_d["price_amount"]), pick_d["currency"]
                row["days"] = int(pick_d["days"])
            row.update(service=svc["key"])
            label = f"VENDII {pick(svc['name_i18n'], 'en')}"
        else:  # inquiry: a question for the marketing desk, nothing to pay
            if not (body.get("brief") or "").strip():
                raise ValidationFailed("tell us what you'd like to promote", code="brief_required")

        # Launch offer: a percentage off the whole order while it runs.
        subtotal = total
        discount = subtotal * (await launch_discount(conn, "marketing"))["pct"] // 100
        total = subtotal - discount
        order = await db.fetch_one(
            conn, "INSERT INTO ads.marketing_orders (account_id, user_id, kind, plan_key, placement_key, service_key, "
                  "with_design, listing_id, starts_at, ends_at, link_url, headline, brief, desktop_asset_id, mobile_asset_id, "
                  "currency, subtotal, discount, total, service_days, status) VALUES (:a, :u, :kind, :plan, :place, :service, "
                  ":design, :listing, :start, :end, :link, :headline, :brief, :desk, :mob, :cur, :sub, :disc, :total, :days, "
                  ":status) RETURNING *",
            {**row, "cur": currency, "sub": subtotal, "disc": discount, "total": total,
             "status": "open" if kind == "inquiry" else "pending_payment"})
        assert order is not None
        if (body.get("brief") or "").strip():
            await _add_message(conn, order["id"], "customer", ctx.actor.user_id, body["brief"].strip())
        await emit(conn, ctx, event_type="marketing.order_created", aggregate_type="marketing_order",
                   aggregate_id=order["id"], payload={"kind": kind, "total": total, "currency": currency})
        if kind == "inquiry":
            await _alert_desk(conn, settings, order, "new_inquiry")
            return {"order_id": order["id"], "code": order["public_code"], "status": "open", "redirect_url": None}
        if total == 0:
            await capture(conn, settings, order["id"], provider_ref=None)
            return {"order_id": order["id"], "code": order["public_code"], "status": "paid", "redirect_url": None}

        from vendii.modules.billing import vat

        terms = await vat.terms(conn)
        c = vat.charge(total, terms)
        provider = str(await setting(conn, "payments.provider", "test"))
        base = f"{settings.public_web_url.rstrip('/')}/{locale}/account/marketing/{order['id']}"
        started = await payments.start(settings, provider, actor=ctx.actor,
                                       order={**dict(order), "total": c.gross, "kind": "marketing", "label": label},
                                       success_url=f"{base}?paid=1", cancel_url=f"{base}?cancelled=1")
        payment = await db.fetch_one(
            conn, "INSERT INTO payment.payments (purpose, ref_type, ref_id, payer_account_id, amount, currency, provider, "
                  "provider_ref, status, idempotency_key, metadata, tax_amount) VALUES (:pur, 'marketing_order', :o, :a, :t, "
                  ":cur, :p, :ref, 'pending', :idem, CAST(:meta AS jsonb), :tax) RETURNING id",
            {"pur": "ad_campaign" if kind == "banner" else "service", "o": order["id"], "a": acc["id"], "t": c.gross,
             "cur": currency, "p": started.provider, "ref": started.provider_ref, "idem": f"mk-order-{order['id']}",
             "tax": c.vat, "meta": json.dumps({"order_code": order["public_code"], **c.meta(terms)})})
        assert payment is not None
        await db.execute(conn, "UPDATE ads.marketing_orders SET payment_id = :p WHERE id = :o", {"p": payment["id"], "o": order["id"]})
    return {"order_id": order["id"], "code": order["public_code"], "status": "pending_payment", "total": c.gross,
            "net": c.net, "vat": c.vat, "vat_pct": terms.pct, "currency": currency, "provider": started.provider,
            "redirect_url": started.redirect_url}


async def pay_test(settings: Settings, ctx: RequestContext, order_id: uuid.UUID) -> dict[str, Any]:
    from vendii.core.platform_settings import test_payments_allowed
    from vendii.modules.promotions import payments

    if not await test_payments_allowed(settings.is_prod, ctx.actor):
        raise payments.payments_unavailable()
    async with db.transaction(ctx) as conn:
        o = await db.fetch_one(conn, "SELECT o.account_id, p.provider FROM ads.marketing_orders o "
                                     "LEFT JOIN payment.payments p ON p.id = o.payment_id WHERE o.id = :id", {"id": order_id})
        if o is None or o["account_id"] != ctx.actor.account_id:
            raise NotFound("order not found")
        if o["provider"] != "test":
            raise Conflict("this order is paid by card", code="not_test_order")
        await capture(conn, settings, order_id, provider_ref=f"test-{order_id}")
    return {"order_id": order_id, "status": "paid"}


async def capture(conn: AsyncConnection, settings: Settings, order_id: uuid.UUID, *, provider_ref: str | None) -> None:
    """Idempotent. Paid → live (own artwork), in design (48 h), or in progress (services)."""
    from vendii.modules.notify.service import notify

    o = await db.fetch_one(conn, "SELECT * FROM ads.marketing_orders WHERE id = :id FOR UPDATE", {"id": order_id})
    if o is None or o["status"] != "pending_payment":
        if o is not None and o["status"] in {"open", "cancelled"}:
            raise Conflict("this order can no longer be paid", code="order_closed")
        return
    if o["payment_id"]:
        await db.execute(conn, "UPDATE payment.payments SET status = 'captured', provider_ref = coalesce(:ref, provider_ref) "
                               "WHERE id = :p", {"ref": provider_ref, "p": o["payment_id"]})
    if o["kind"] == "banner" and not o["with_design"]:
        await db.execute(conn, "UPDATE ads.marketing_orders SET paid_at = now() WHERE id = :id", {"id": order_id})
        await _put_live(conn, settings, order_id)
        await _add_message(conn, order_id, "system", None, "payment_received_banner_scheduled")
    else:
        hours = await setting_int(conn, "marketing.design_hours", 48, lo=1, hi=720) if o["kind"] == "banner" else int(
            await db.fetch_val(conn, "SELECT delivery_hours FROM ads.marketing_services WHERE key = :k", {"k": o["service_key"]}) or 48)
        status = "in_design" if o["kind"] == "banner" else "in_progress"
        await db.execute(conn, "UPDATE ads.marketing_orders SET status = :s, paid_at = now(), "
                               "due_at = now() + make_interval(hours => :h), "
                               "starts_at = CASE WHEN service_days IS NOT NULL THEN now() ELSE starts_at END, "
                               "ends_at = CASE WHEN service_days IS NOT NULL THEN now() + make_interval(days => service_days) "
                               "ELSE ends_at END WHERE id = :id", {"s": status, "h": hours, "id": order_id})
        await _add_message(conn, order_id, "system", None, f"payment_received_{status}")
    await notify(conn, account_id=o["account_id"], kind="marketing_paid", title_key="notify.marketing_paid",
                 params={"code": o["public_code"]}, link=f"/account/marketing/{order_id}")
    await _alert_desk(conn, settings, o, "paid_order")
    await emit(conn, None, event_type="marketing.order_paid", aggregate_type="marketing_order", aggregate_id=order_id,
               payload={"kind": o["kind"]})


async def _variant_url(conn: AsyncConnection, settings: Settings, asset_id: uuid.UUID | None, prefer: tuple[str, ...]) -> str | None:
    from vendii.modules.media.service import public_url

    if asset_id is None:
        return None
    rows = {r["variant"]: r["storage_key"] for r in await db.fetch_all(
        conn, "SELECT variant, storage_key FROM media.variants WHERE asset_id = :a", {"a": asset_id})}
    for v in prefer:
        if v in rows:
            return public_url(settings, rows[v])
    return None  # the original upload is never public (it still carries its EXIF)


async def _put_live(conn: AsyncConnection, settings: Settings, order_id: uuid.UUID) -> None:
    """Create the rotating banner for a paid campaign (scheduled until its start date)."""
    o = await db.fetch_one(conn, "SELECT o.*, a.display_name FROM ads.marketing_orders o "
                                 "JOIN identity.accounts a ON a.id = o.account_id WHERE o.id = :id", {"id": order_id})
    assert o is not None
    desktop = await _variant_url(conn, settings, o["desktop_asset_id"], ("full_1600", "card_640"))
    mobile = await _variant_url(conn, settings, o["mobile_asset_id"], ("full_1600", "card_640")) or desktop
    if not desktop:
        raise ValidationFailed("the banner artwork is missing", code="creative_required")
    # Times come from the database clock, so "live now" and the slot's own query agree.
    days = int(await db.fetch_val(conn, "SELECT days FROM ads.banner_plans WHERE key = :k", {"k": o["plan_key"]}) or 7)
    banner = await db.fetch_one(
        conn, "INSERT INTO ads.house_banners (placement_key, name, kind, title_i18n, image_url, image_mobile_url, alt_text, "
              "link_url, sponsor, weight, starts_at, ends_at, is_active) VALUES (:p, :n, 'creative', CAST(:t AS jsonb), :img, "
              ":mob, :alt, :link, :sponsor, 10, greatest(coalesce(CAST(:s AS timestamptz), now()), now()), "
              "greatest(coalesce(CAST(:s AS timestamptz), now()), now()) + make_interval(days => :d), true) "
              "RETURNING id, starts_at, ends_at, starts_at <= now() AS live_now",
        {"p": o["placement_key"], "n": f"{o['public_code']} · {o['display_name']}", "t": db.jsonb({}), "img": desktop,
         "mob": mobile, "alt": o["headline"] or o["display_name"], "link": o["link_url"] or f"/u/{o['account_id']}",
         "sponsor": o["display_name"], "s": o["starts_at"], "d": days})
    assert banner is not None
    await db.execute(conn, "UPDATE ads.marketing_orders SET banner_id = :b, status = :st, starts_at = :s, ends_at = :e, "
                           "delivered_at = coalesce(delivered_at, CASE WHEN with_design THEN now() END) WHERE id = :id",
                     {"b": banner["id"], "st": "live" if banner["live_now"] else "scheduled", "s": banner["starts_at"],
                      "e": banner["ends_at"], "id": order_id})


async def open_listing_social(conn: AsyncConnection, ad_order: dict[str, Any], item: dict[str, Any]) -> uuid.UUID:
    """A social add-on paid together with a listing promotion becomes work for the marketing desk."""
    from vendii.config import get_settings

    hours = int(await db.fetch_val(conn, "SELECT delivery_hours FROM ads.marketing_services WHERE key = :k",
                                   {"k": item["product_key"]}) or 48)
    o = await db.fetch_one(
        conn, "INSERT INTO ads.marketing_orders (account_id, user_id, kind, service_key, listing_id, currency, subtotal, "
              "total, status, paid_at, due_at, starts_at, ends_at, service_days, source_order_id) "
              "VALUES (:a, :u, 'service', :k, :l, :cur, :amt, :amt, 'in_progress', now(), now() + make_interval(hours => :h), "
              "now(), now() + make_interval(hours => :dur), :days, :src) RETURNING *",
        {"a": ad_order["account_id"], "u": ad_order["user_id"], "k": item["product_key"], "l": ad_order["listing_id"],
         "cur": ad_order["currency"], "amt": int(item["amount"]), "h": hours, "dur": int(item["hours"]),
         "days": max(1, int(item["hours"]) // 24), "src": ad_order["id"]})
    assert o is not None
    await _add_message(conn, o["id"], "system", None, "payment_received_in_progress")
    await _alert_desk(conn, get_settings(), o, "listing_social")
    return uuid.UUID(str(o["id"]))


# --- the conversation -----------------------------------------------------------------------------------------

async def _add_message(conn: AsyncConnection, order_id: uuid.UUID, author: str, user_id: uuid.UUID | None, body: str,
                       asset_id: uuid.UUID | None = None) -> dict[str, Any]:
    m = await db.fetch_one(conn, "INSERT INTO ads.marketing_messages (order_id, author, user_id, body, asset_id) "
                                 "VALUES (:o, :a, :u, :b, :as) RETURNING id, author, body, asset_id, created_at",
                           {"o": order_id, "a": author, "u": user_id, "b": body[:4000], "as": asset_id})
    unread = {"customer": "staff_unread = staff_unread + 1", "staff": "customer_unread = customer_unread + 1"}.get(author)
    await db.execute(conn, f"UPDATE ads.marketing_orders SET last_message_at = now(){', ' + unread if unread else ''} "
                           "WHERE id = :o", {"o": order_id})
    assert m is not None
    return dict(m)


async def _messages(conn: AsyncConnection, order_id: uuid.UUID) -> list[dict[str, Any]]:
    return await db.fetch_all(
        conn, "SELECT id, author, body, asset_id, created_at FROM ads.marketing_messages "
              "WHERE order_id = :o ORDER BY created_at", {"o": order_id})


async def _alert_desk(conn: AsyncConnection, settings: Settings, order: dict[str, Any], what: str) -> None:
    """Email the marketing desk (if an address is set); the dashboard always shows the order."""
    to = str(await setting(conn, "marketing.desk_email", "") or "").strip()
    if not to:
        return
    from vendii.modules.notify.channels import send_email
    from vendii.modules.notify.templates import render_staff

    link = f"{settings.public_web_url.rstrip('/')}/en/admin/marketing?order={order['id']}"
    subject = f"[VENDII marketing] {what.replace('_', ' ')} · {order['public_code']}"
    mail = render_staff(subject, [f"Marketing order {order['public_code']}: {what.replace('_', ' ')}."],
                        cta_url=link, facts=[("Order", str(order["public_code"])), ("Event", what.replace("_", " "))])
    try:
        await send_email(settings, to=to, subject=subject, html=mail.html, text=mail.text, tags={"kind": "marketing_desk"})
    except Exception as exc:  # the order stands; the email is a courtesy
        from vendii.core.logging import log

        log.info(f"marketing_desk_email_skipped reason={exc}")


def _order_out(o: dict[str, Any], **extra: Any) -> dict[str, Any]:
    out = {k: o[k] for k in o if k not in {"account_id"}}
    out.update(extra)
    return out


async def my_orders(ctx: RequestContext) -> list[dict[str, Any]]:
    account_id = ctx.actor.require_account()
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, f"SELECT {ORDER_COLUMNS} FROM ads.marketing_orders o WHERE o.account_id = :a "
                                        "ORDER BY o.created_at DESC LIMIT 100", {"a": account_id})
    return [_order_out(r) for r in rows]


async def get_order(ctx: RequestContext, order_id: uuid.UUID) -> dict[str, Any]:
    account_id = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        o = await db.fetch_one(conn, f"SELECT {ORDER_COLUMNS} FROM ads.marketing_orders o WHERE o.id = :id", {"id": order_id})
        if o is None or o["account_id"] != account_id:
            raise NotFound("order not found")
        await db.execute(conn, "UPDATE ads.marketing_orders SET customer_unread = 0 WHERE id = :id", {"id": order_id})
        msgs = await _messages(conn, order_id)
    return _order_out(o, messages=msgs)


async def customer_message(settings: Settings, ctx: RequestContext, order_id: uuid.UUID, body: str,
                           asset_id: uuid.UUID | None) -> dict[str, Any]:
    account_id = ctx.actor.require_account()
    async with db.transaction(ctx) as conn:
        o = await db.fetch_one(conn, "SELECT * FROM ads.marketing_orders WHERE id = :id FOR UPDATE", {"id": order_id})
        if o is None or o["account_id"] != account_id:
            raise NotFound("order not found")
        await _check_asset(conn, account_id, asset_id)
        m = await _add_message(conn, order_id, "customer", ctx.actor.user_id, body, asset_id)
        await _alert_desk(conn, settings, o, "new_message")
    return m


# --- the marketing desk (staff) -------------------------------------------------------------------------------

async def desk_orders(status: str | None) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn, f"SELECT {ORDER_COLUMNS}, a.display_name AS business FROM ads.marketing_orders o "
                  "JOIN identity.accounts a ON a.id = o.account_id "
                  "WHERE (CAST(:s AS text) IS NULL AND o.status IN ('open','in_design','in_progress','pending_payment','scheduled','live')) "
                  "   OR o.status = CAST(:s AS text) "
                  "ORDER BY (o.staff_unread > 0) DESC, o.due_at NULLS LAST, o.created_at DESC LIMIT 200", {"s": status})
    return [dict(r) for r in rows]


async def desk_order(ctx: RequestContext, order_id: uuid.UUID) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        o = await db.fetch_one(conn, f"SELECT {ORDER_COLUMNS}, a.display_name AS business FROM ads.marketing_orders o "
                                     "JOIN identity.accounts a ON a.id = o.account_id WHERE o.id = :id", {"id": order_id})
        if o is None:
            raise NotFound("order not found")
        await db.execute(conn, "UPDATE ads.marketing_orders SET staff_unread = 0 WHERE id = :id", {"id": order_id})
        msgs = await _messages(conn, order_id)
    return {**dict(o), "messages": msgs}


async def staff_message(ctx: RequestContext, order_id: uuid.UUID, body: str, asset_id: uuid.UUID | None) -> dict[str, Any]:
    from vendii.modules.notify.service import notify

    async with db.transaction(ctx) as conn:
        o = await db.fetch_one(conn, "SELECT account_id, public_code FROM ads.marketing_orders WHERE id = :id", {"id": order_id})
        if o is None:
            raise NotFound("order not found")
        m = await _add_message(conn, order_id, "staff", ctx.actor.user_id, body, asset_id)
        await notify(conn, account_id=o["account_id"], kind="marketing_message", title_key="notify.marketing_message",
                     params={"code": o["public_code"]}, link=f"/account/marketing/{order_id}", dedupe_window_s=600)
    return m


async def deliver(settings: Settings, ctx: RequestContext, order_id: uuid.UUID, body: dict[str, Any]) -> dict[str, Any]:
    """The desk hands over the work: a designed banner goes live; a social package is marked delivered."""
    from vendii.modules.notify.service import email_account, notify

    async with db.transaction(ctx) as conn:
        o = await db.fetch_one(conn, "SELECT * FROM ads.marketing_orders WHERE id = :id FOR UPDATE", {"id": order_id})
        if o is None:
            raise NotFound("order not found")
        if o["status"] not in {"in_design", "in_progress"}:
            raise Conflict(f"a {o['status']} order can't be delivered", code="not_deliverable")
        if o["status"] == "in_design":
            if not body.get("desktop_asset_id"):
                raise ValidationFailed("attach the finished banner", code="creative_required")
            # The desk's artwork, uploaded by staff, is stored on the customer's order.
            await db.execute(
                conn, "UPDATE ads.marketing_orders SET desktop_asset_id = :d, mobile_asset_id = coalesce(:m, mobile_asset_id), "
                      "link_url = coalesce(:l, link_url), headline = coalesce(:h, headline) WHERE id = :id",
                {"d": body["desktop_asset_id"], "m": body.get("mobile_asset_id"), "l": body.get("link_url"),
                 "h": body.get("headline"), "id": order_id})
            await _put_live(conn, settings, order_id)
            template = "marketing_banner_live"
        else:
            await db.execute(conn, "UPDATE ads.marketing_orders SET status = 'delivered', delivered_at = now(), "
                                   "deliverable_url = coalesce(:u, deliverable_url) WHERE id = :id",
                             {"u": body.get("deliverable_url"), "id": order_id})
            template = "marketing_delivered"
        if (body.get("note") or "").strip():
            await _add_message(conn, order_id, "staff", ctx.actor.user_id, body["note"].strip())
        await _add_message(conn, order_id, "system", None, template)
        await notify(conn, account_id=o["account_id"], kind=template, title_key=f"notify.{template}",
                     params={"code": o["public_code"]}, link=f"/account/marketing/{order_id}")
        await email_account(conn, settings, o["account_id"], template, {"code": o["public_code"]},
                            f"/account/marketing/{order_id}")
    return await desk_order(ctx, order_id)


# --- periodic -------------------------------------------------------------------------------------------------

async def tick(conn: AsyncConnection) -> int:
    """Scheduled campaigns go live at their start; finished ones end."""
    started = await db.fetch_all(conn, "UPDATE ads.marketing_orders SET status = 'live' WHERE status = 'scheduled' "
                                       "AND starts_at <= now() RETURNING id")
    ended = await db.fetch_all(conn, "UPDATE ads.marketing_orders SET status = 'ended' WHERE status IN ('live','scheduled') "
                                     "AND ends_at <= now() RETURNING id, account_id, public_code")
    if ended:
        from vendii.modules.notify.service import notify

        for r in ended:
            await notify(conn, account_id=r["account_id"], kind="marketing_ended", title_key="notify.marketing_ended",
                         params={"code": r["public_code"]}, link=f"/account/marketing/{r['id']}")
    return len(started) + len(ended)
