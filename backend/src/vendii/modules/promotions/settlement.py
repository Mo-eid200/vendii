"""What happens to a purchase when the payment provider reports money moving.

* A payment that arrives for a checkout that was already closed (expired, replaced, cancelled) is never lost: the
  payment is recorded as captured and flagged `needs_refund`, the team is told, and the provider gets a normal
  answer so it stops retrying. Nothing is switched on for an order nobody can pay any more.
* A refund or a lost chargeback takes back what was bought: boosts stop, the plan ends, the banner comes down.

Provider-agnostic: Stripe, 2Checkout and the coming bank gateway all settle through here.
"""

from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.errors import Conflict
from vendii.core.logging import log
from vendii.core.outbox import emit

Kind = Literal["promotion", "subscription", "marketing"]
TABLES: dict[str, str] = {"promotion": "ads.orders", "marketing": "ads.marketing_orders",
                          "subscription": "payment.subscriptions"}


def kind_of(raw: str | None) -> Kind:
    return "marketing" if raw == "marketing" else "subscription" if raw == "subscription" else "promotion"


async def settle_paid(conn: AsyncConnection, settings: Settings, kind: Kind, order_id: uuid.UUID, *,
                      provider_ref: str | None) -> str:
    """Switch the purchase on. Returns 'captured', or 'needs_refund' when the checkout had already closed."""
    from vendii.modules.billing.service import capture as capture_plan
    from vendii.modules.marketing.service import capture as capture_marketing
    from vendii.modules.promotions.service import _capture as capture_promotion

    try:
        async with conn.begin_nested():
            if kind == "marketing":
                await capture_marketing(conn, settings, order_id, provider_ref=provider_ref)
            elif kind == "subscription":
                await capture_plan(conn, order_id, provider_ref=provider_ref)
            else:
                await capture_promotion(conn, order_id, provider_ref=provider_ref)
        return "captured"
    except Conflict as exc:
        if exc.code != "order_closed":
            raise
    await hold_for_refund(conn, settings, kind, order_id, provider_ref=provider_ref, reason="paid_after_close")
    return "needs_refund"


async def hold_for_refund(conn: AsyncConnection, settings: Settings, kind: Kind, order_id: uuid.UUID, *,
                          provider_ref: str | None, reason: str) -> None:
    payment_id = await db.fetch_val(conn, f"SELECT payment_id FROM {TABLES[kind]} WHERE id = :id", {"id": order_id})
    if payment_id:
        await db.execute(
            conn, "UPDATE payment.payments SET status = 'captured', provider_ref = coalesce(:ref, provider_ref), "
                  "metadata = metadata || CAST(:m AS jsonb) WHERE id = :p",
            {"p": payment_id, "ref": provider_ref, "m": db.jsonb({"needs_refund": True, "refund_reason": reason})})
    log.error("payment_needs_refund", kind=kind, order=str(order_id), ref=provider_ref, reason=reason)
    await emit(conn, None, event_type="payment.needs_refund", aggregate_type=kind, aggregate_id=order_id,
               payload={"payment_id": str(payment_id) if payment_id else None, "provider_ref": provider_ref,
                        "reason": reason})
    await _alert_finance(conn, settings, kind, order_id, reason)


async def reverse(conn: AsyncConnection, kind: Kind, order_id: uuid.UUID, *, reason: str) -> None:
    """Take back what a refunded or charged-back order bought. Idempotent."""
    if kind == "promotion":
        listing_id = await db.fetch_val(conn, "UPDATE ads.orders SET status = 'refunded' WHERE id = :id "
                                              "AND status IN ('paid', 'refunded') RETURNING listing_id", {"id": order_id})
        await db.execute(conn, "UPDATE ads.boosts SET status = 'refunded' WHERE status = 'active' AND order_item_id IN "
                               "(SELECT id FROM ads.order_items WHERE order_id = :o)", {"o": order_id})
        await db.execute(conn, "UPDATE ads.marketing_orders SET status = 'cancelled' WHERE source_order_id = :o "
                               "AND status NOT IN ('delivered', 'ended', 'cancelled')", {"o": order_id})
        if listing_id:
            from vendii.modules.promotions.service import refresh_listing

            await refresh_listing(conn, listing_id)
    elif kind == "subscription":
        await db.execute(conn, "UPDATE payment.subscriptions SET status = 'cancelled', cancelled_at = now(), "
                               "cancel_at_period_end = false WHERE id = :id AND status IN ('trialing', 'active', 'past_due')",
                         {"id": order_id})
    else:
        banner = await db.fetch_val(conn, "UPDATE ads.marketing_orders SET status = 'cancelled' WHERE id = :id "
                                          "AND status <> 'cancelled' RETURNING banner_id", {"id": order_id})
        if banner:
            await db.execute(conn, "UPDATE ads.house_banners SET is_active = false WHERE id = :b", {"b": banner})
    await emit(conn, None, event_type="payment.reversed", aggregate_type=kind, aggregate_id=order_id,
               payload={"reason": reason})


async def _alert_finance(conn: AsyncConnection, settings: Settings, kind: str, order_id: uuid.UUID, reason: str) -> None:
    """Email the finance address (Settings → payments.finance_email) when money needs a person. Best effort."""
    from vendii.core.platform_settings import setting

    to = str(await setting(conn, "payments.finance_email", "") or "").strip()
    if not to:
        return
    from vendii.modules.notify.channels import send_email
    from vendii.modules.notify.templates import render_staff

    subject = f"[VENDII payments] {reason.replace('_', ' ')} · {kind} {order_id}"
    mail = render_staff(subject, ["Refund it from the gateway, then note it on the payment in the dashboard."],
                        cta_url=f"{settings.public_web_url.rstrip('/')}/en/admin",
                        facts=[("Reason", reason.replace("_", " ")), ("Order", f"{kind} {order_id}")])
    try:
        await send_email(settings, to=to, subject=subject, html=mail.html, text=mail.text, tags={"kind": "payments_alert"})
    except Exception as exc:  # the flag on the payment is the record; the email is a courtesy
        log.info(f"payments_alert_email_skipped reason={exc}")


