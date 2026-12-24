"""Plans and monthly passes.

A paid plan is a monthly pass: paid up front (test mode or Stripe Checkout), never charged again without the
person pressing Pay. Paying again for the same plan extends the running pass; paying for another plan
switches at once. Three days before a pass ends the account is reminded; at the end it falls back to the
free plan for its kind, and a business workspace follows (smaller plan, nothing deleted).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from vendii.core.outbox import audit, emit
from vendii.core.platform_settings import setting, setting_int
from vendii.modules.billing import quota
from vendii.modules.promotions import payments

BILLING_ROLES = {"owner", "admin"}


def _loc(v: dict[str, str] | None, locale: str) -> str:
    v = v or {}
    return v.get(locale) or v.get("en") or next(iter(v.values()), "")


def _plan_out(p: dict[str, Any], locale: str, terms: Any = None) -> dict[str, Any]:
    """A plan as customers see it: the price with VAT (stored net), and the VAT inside it."""
    from vendii.modules.billing import vat

    e = {**quota.FALLBACK, **(p["entitlements"] or {})}
    c = vat.charge(int(p["price_amount"] or 0), terms or vat.Vat(0, False))
    return {"key": p["key"], "name": _loc(p["name_i18n"], locale), "description": _loc(p.get("description_i18n"), locale),
            "audience": p["audience"], "price_amount": c.gross, "price_net": c.net, "vat": c.vat, "currency": p["currency"],
            "interval": p["interval"], "is_default": p["is_default"],
            "agent_negotiations": quota.limit_of({"entitlements": e}, "agent_negotiations"),
            "ai_credits": quota.limit_of({"entitlements": e}, "ai_credits"),
            "workspace": bool(e.get("workspace")), "workspace_plan": e.get("qpip_plan"),
            "photos_per_listing": _photos(e.get("photos_per_listing"))}


def _photos(v: Any) -> int | None:
    """Photos per listing on a plan; None = no limit (the platform cap still applies)."""
    try:
        n = int(v if v is not None else 8)
    except (TypeError, ValueError):
        return 8
    return None if n < 0 else n


async def plans(locale: str, audience: str | None = None) -> list[dict[str, Any]]:
    """Public price list."""
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, "SELECT * FROM payment.plans WHERE is_active AND (CAST(:a AS text) IS NULL "
                                        "OR audience = :a) ORDER BY sort, price_amount", {"a": audience})
        from vendii.modules.billing import vat

        terms = await vat.terms(conn)
    return [_plan_out(dict(r), locale, terms) for r in rows]


async def _account(conn: AsyncConnection, ctx: RequestContext, *, manage: bool) -> dict[str, Any]:
    acc = await db.fetch_one(conn, "SELECT id, kind, display_name, organization_id, status FROM identity.accounts "
                                   "WHERE id = :a", {"a": ctx.actor.require_account()})
    if acc is None:
        raise NotFound("account not found")
    if manage and acc["kind"] != "individual":
        role = await db.fetch_val(conn, "SELECT role FROM identity.organization_members WHERE organization_id = :o "
                                        "AND user_id = :u AND removed_at IS NULL",
                                  {"o": acc["organization_id"], "u": ctx.actor.require_user()})
        if role not in BILLING_ROLES:
            raise Forbidden("only the owner or an admin can change the business plan")
    return acc


async def mine(ctx: RequestContext) -> dict[str, Any]:
    """The account's plan, this month's meters, the plans it can switch to, and recent passes."""
    async with db.read_only() as conn:
        acc = await _account(conn, ctx, manage=False)
        u = await quota.usage(conn, acc["id"])
        options = await db.fetch_all(conn, "SELECT * FROM payment.plans WHERE is_active AND audience = :a ORDER BY sort, "
                                           "price_amount", {"a": quota.audience_of(acc["kind"])})
        from vendii.modules.billing import vat

        terms = await vat.terms(conn)
        history = await db.fetch_all(
            conn, "SELECT s.id, s.public_code, s.plan_key, s.status, s.amount, s.currency, s.current_period_start, "
                  "s.current_period_end, s.cancel_at_period_end, s.created_at, p.provider FROM payment.subscriptions s "
                  "LEFT JOIN payment.payments p ON p.id = s.payment_id WHERE s.account_id = :a "
                  "AND s.status <> 'incomplete' ORDER BY s.created_at DESC LIMIT 12", {"a": acc["id"]})
    plan = u["plan"]
    return {
        "account": {"id": acc["id"], "kind": acc["kind"], "name": acc["display_name"]},
        "plan": {**_plan_out({**plan, "description_i18n": None, "interval": "month"}, ctx.actor.locale, terms),
                 "subscription_id": plan.get("subscription_id"), "status": plan.get("subscription_status"),
                 "renews": False, "ends_at": plan.get("current_period_end"),
                 "cancel_at_period_end": plan.get("cancel_at_period_end")} if plan.get("key") else None,
        "meters": u["meters"], "resets_at": u["resets_at"],
        "options": [_plan_out(dict(r), ctx.actor.locale, terms) for r in options],
        "history": history,
    }


async def subscribe(settings: Settings, ctx: RequestContext, plan_key: str, locale: str) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        acc = await _account(conn, ctx, manage=True)
        if acc["status"] != "active":
            raise Forbidden("this account is not active")
        plan = await db.fetch_one(conn, "SELECT * FROM payment.plans WHERE key = :k AND is_active", {"k": plan_key})
        if plan is None:
            raise NotFound("plan not found")
        if plan["audience"] != quota.audience_of(acc["kind"]):
            raise ValidationFailed("this plan is for another kind of account", code="plan_audience")
        if plan["price_amount"] <= 0:
            raise Conflict("this plan is free: cancel the paid plan instead", code="plan_free")
        # One open checkout per account: an earlier unpaid one is dropped.
        await db.execute(conn, "UPDATE payment.subscriptions SET status = 'expired' WHERE account_id = :a "
                               "AND status = 'incomplete'", {"a": acc["id"]})
        sub = await db.fetch_one(
            conn, "INSERT INTO payment.subscriptions (account_id, user_id, plan_key, status, current_period_start, "
                  "current_period_end, amount, currency) VALUES (:a, :u, :p, 'incomplete', now(), now() + interval '1 month', "
                  ":amt, :cur) RETURNING *",
            {"a": acc["id"], "u": ctx.actor.user_id, "p": plan_key, "amt": plan["price_amount"], "cur": plan["currency"]})
        assert sub is not None
        from vendii.modules.billing import vat

        terms = await vat.terms(conn)
        c = vat.charge(int(plan["price_amount"]), terms)
        provider = str(await setting(conn, "payments.provider", "test"))
        base = f"{settings.public_web_url.rstrip('/')}/{locale}/account/plan"
        started = await payments.start(
            settings, provider, actor=ctx.actor,
            order={"id": sub["id"], "currency": plan["currency"], "total": c.gross, "public_code": sub["public_code"],
                   "kind": "subscription", "label": f"VENDII {_loc(plan['name_i18n'], 'en')} — 1 month"},
            success_url=f"{base}?paid={sub['public_code']}", cancel_url=f"{base}?cancelled={sub['public_code']}")
        pay_id = await db.fetch_val(
            conn, "INSERT INTO payment.payments (purpose, ref_type, ref_id, payer_account_id, amount, currency, provider, "
                  "provider_ref, status, idempotency_key, metadata, tax_amount) VALUES ('subscription', 'subscription', :s, :a, "
                  ":t, :cur, :p, :ref, 'pending', :idem, CAST(:meta AS jsonb), :tax) RETURNING id",
            {"s": sub["id"], "a": acc["id"], "t": c.gross, "cur": plan["currency"], "p": started.provider,
             "ref": started.provider_ref, "idem": f"subscription-{sub['id']}", "tax": c.vat,
             "meta": db.jsonb({"code": sub["public_code"], "plan": plan_key, **c.meta(terms)})})
        await db.execute(conn, "UPDATE payment.subscriptions SET payment_id = :p WHERE id = :s", {"p": pay_id, "s": sub["id"]})
        await audit(conn, ctx, action="subscription.checkout", target_type="account", target_id=acc["id"],
                    after={"plan": plan_key, "code": sub["public_code"]})
    return {"subscription_id": sub["id"], "code": sub["public_code"], "status": "pending_payment",
            "total": c.gross, "net": c.net, "vat": c.vat, "vat_pct": terms.pct, "currency": plan["currency"],
            "provider": started.provider,
            "redirect_url": started.redirect_url}


async def pay_test(settings: Settings, ctx: RequestContext, subscription_id: uuid.UUID) -> dict[str, Any]:
    from vendii.core.platform_settings import test_payments_allowed

    if not await test_payments_allowed(settings.is_prod, ctx.actor):
        raise payments.payments_unavailable()
    async with db.transaction(ctx) as conn:
        s = await db.fetch_one(conn, "SELECT s.*, p.provider FROM payment.subscriptions s LEFT JOIN payment.payments p "
                                     "ON p.id = s.payment_id WHERE s.id = :id FOR UPDATE OF s", {"id": subscription_id})
        if s is None or s["account_id"] != ctx.actor.account_id:
            raise NotFound("subscription not found")
        await _account(conn, ctx, manage=True)  # only the owner or an admin buys the business plan
        if s["provider"] != "test":
            raise Conflict("this plan is paid by card", code="not_test_order")
        await capture(conn, subscription_id, provider_ref=f"test-{s['public_code']}")
    return {"subscription_id": subscription_id, "status": "active"}


async def capture(conn: AsyncConnection, subscription_id: uuid.UUID, *, provider_ref: str | None) -> None:
    """Idempotent. Same plan: the new month starts when the running one ends. Another plan: switch now."""
    from vendii.modules.notify.service import notify

    s = await db.fetch_one(conn, "SELECT * FROM payment.subscriptions WHERE id = :id FOR UPDATE", {"id": subscription_id})
    if s is None or s["status"] in {"active", "trialing"}:
        return
    if s["status"] != "incomplete":
        raise Conflict("this checkout can no longer be paid", code="order_closed")
    cur = await db.fetch_one(conn, "SELECT * FROM payment.subscriptions WHERE account_id = :a AND status IN "
                                   "('trialing','active','past_due') FOR UPDATE", {"a": s["account_id"]})
    start_sql = "now()"
    params: dict[str, Any] = {"id": subscription_id, "pay": s["payment_id"], "ref": provider_ref}
    if cur is not None:
        if cur["plan_key"] == s["plan_key"] and cur["current_period_end"] is not None:
            start_sql = "greatest(now(), CAST(:prev_end AS timestamptz))"
            params["prev_end"] = cur["current_period_end"]
            await db.execute(conn, "UPDATE payment.subscriptions SET status = 'expired' WHERE id = :id", {"id": cur["id"]})
        else:
            await db.execute(conn, "UPDATE payment.subscriptions SET status = 'cancelled', cancelled_at = now() "
                                   "WHERE id = :id", {"id": cur["id"]})
    await db.execute(
        conn, f"UPDATE payment.subscriptions SET status = 'active', provider = (SELECT provider FROM payment.payments "
              f"WHERE id = :pay), provider_ref = :ref, current_period_start = {start_sql}, "
              f"current_period_end = {start_sql} + interval '1 month', reminded_at = NULL WHERE id = :id",
        params)
    if s["payment_id"]:
        await db.execute(conn, "UPDATE payment.payments SET status = 'captured', provider_ref = coalesce(:ref, provider_ref) "
                               "WHERE id = :p", {"p": s["payment_id"], "ref": provider_ref})
    await emit(conn, None, event_type="subscription.activated", aggregate_type="account", aggregate_id=s["account_id"],
               payload={"plan": s["plan_key"], "subscription_id": str(subscription_id)})
    await notify(conn, account_id=s["account_id"], kind="plan_active", title_key="notify.plan_active",
                 params={"plan": s["plan_key"]}, link="/account/plan")


async def cancel(ctx: RequestContext) -> dict[str, Any]:
    """Stop at the end of the month already paid (nothing is ever charged automatically)."""
    async with db.transaction(ctx) as conn:
        acc = await _account(conn, ctx, manage=True)
        n = await db.fetch_val(conn, "UPDATE payment.subscriptions SET cancel_at_period_end = true WHERE account_id = :a "
                                     "AND status IN ('trialing','active','past_due') RETURNING current_period_end", {"a": acc["id"]})
        if n is None:
            raise NotFound("there is no paid plan to cancel", code="no_subscription")
        await audit(conn, ctx, action="subscription.cancelled", target_type="account", target_id=acc["id"], after={})
    return {"ends_at": n}


async def resume(ctx: RequestContext) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        acc = await _account(conn, ctx, manage=True)
        n = await db.fetch_val(conn, "UPDATE payment.subscriptions SET cancel_at_period_end = false WHERE account_id = :a "
                                     "AND status IN ('trialing','active','past_due') RETURNING current_period_end", {"a": acc["id"]})
        if n is None:
            raise NotFound("there is no paid plan", code="no_subscription")
    return {"ends_at": n}


# --- periodic: reminders and expiry ----------------------------------------------------------------------------

async def tick(conn: AsyncConnection) -> int:
    """Remind before a pass ends; end passes that ran out (the worker runs this every few minutes)."""
    from vendii.modules.notify.service import notify

    days = await setting_int(conn, "billing.renewal_reminder_days", 3, lo=0, hi=14)
    due = await db.fetch_all(
        conn, "UPDATE payment.subscriptions SET reminded_at = now() WHERE status = 'active' AND reminded_at IS NULL "
              "AND current_period_end > now() AND current_period_end < now() + make_interval(days => :d) "
              "RETURNING account_id, plan_key, current_period_end, cancel_at_period_end", {"d": days})
    for r in due:
        await notify(conn, account_id=r["account_id"], kind="plan_ending", title_key="notify.plan_ending",
                     params={"plan": r["plan_key"], "ends_at": r["current_period_end"].isoformat(),
                             "cancelled": bool(r["cancel_at_period_end"])}, link="/account/plan")
    ended = await db.fetch_all(
        conn, "UPDATE payment.subscriptions SET status = 'expired' WHERE status IN ('trialing','active','past_due') "
              "AND current_period_end <= now() RETURNING id, account_id, plan_key")
    for r in ended:
        await emit(conn, None, event_type="subscription.expired", aggregate_type="account", aggregate_id=r["account_id"],
                   payload={"plan": r["plan_key"], "subscription_id": str(r["id"])})
        await notify(conn, account_id=r["account_id"], kind="plan_ended", title_key="notify.plan_ended",
                     params={"plan": r["plan_key"]}, link="/account/plan")
    # Unpaid checkouts older than a day are dropped.
    await db.execute(conn, "UPDATE payment.subscriptions SET status = 'expired' WHERE status = 'incomplete' "
                           "AND created_at < now() - interval '1 day'")
    return len(due) + len(ended)
