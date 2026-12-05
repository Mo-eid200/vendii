"""Plans and monthly allowances.

An account's plan is its running subscription, or else the default (free) plan for its kind. Allowances are
counted per calendar month (UTC). Every charge carries a `ref`, so the same negotiation or translation is
never counted twice, whatever retries happen.

    agent_negotiations  a VENDII agent negotiates for the account (mandate, listing agent, buyer hunt)
    ai_credits          AI-written assistant replies and message translations

`consume(strict=True)` raises QuotaExceeded (HTTP 402) for things a person does by hand, so the app can offer
an upgrade. Background work uses strict=False: it gets False and falls back (rules-only reply, no agent).
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.errors import QuotaExceeded

Metric = Literal["agent_negotiations", "ai_credits"]
METRICS: tuple[Metric, ...] = ("agent_negotiations", "ai_credits")
# Used only if an admin deactivates every default plan: small, never unlimited.
FALLBACK = {"agent_negotiations": 3, "ai_credits": 100, "workspace": False, "qpip_plan": None}

PLAN_SQL = (
    "SELECT p.key, p.name_i18n, p.audience, p.price_amount, p.currency, p.entitlements, p.is_default, "
    "s.id AS subscription_id, s.status AS subscription_status, s.current_period_end, s.cancel_at_period_end "
    "FROM payment.subscriptions s JOIN payment.plans p ON p.key = s.plan_key "
    "WHERE s.account_id = :a AND s.status IN ('trialing','active','past_due') AND s.current_period_end > now() "
    "ORDER BY s.current_period_end DESC LIMIT 1")
DEFAULT_SQL = (
    "SELECT p.key, p.name_i18n, p.audience, p.price_amount, p.currency, p.entitlements, p.is_default, "
    "NULL::uuid AS subscription_id, NULL::text AS subscription_status, NULL::timestamptz AS current_period_end, "
    "false AS cancel_at_period_end "
    "FROM identity.accounts a JOIN payment.plans p ON p.is_default AND p.is_active "
    "AND p.audience = CASE a.kind WHEN 'individual' THEN 'individual' ELSE 'organization' END WHERE a.id = :a")


def audience_of(kind: str) -> str:
    return "individual" if kind == "individual" else "organization"


async def plan_for(conn: AsyncConnection, account_id: uuid.UUID | str) -> dict[str, Any]:
    row = await db.fetch_one(conn, PLAN_SQL, {"a": account_id}) or await db.fetch_one(conn, DEFAULT_SQL, {"a": account_id})
    if row is None:
        return {"key": None, "entitlements": dict(FALLBACK), "subscription_id": None, "is_default": True}
    out = dict(row)
    out["entitlements"] = {**FALLBACK, **(row["entitlements"] or {})}
    return out


def limit_of(plan: dict[str, Any], metric: Metric) -> int | None:
    """None = no limit."""
    v = plan["entitlements"].get(metric)
    try:
        n = int(v)
    except (TypeError, ValueError):
        return 0
    return None if n < 0 else n


async def _period(conn: AsyncConnection) -> Any:
    return await db.fetch_val(conn, "SELECT date_trunc('month', now() AT TIME ZONE 'UTC')::date")


async def usage(conn: AsyncConnection, account_id: uuid.UUID | str) -> dict[str, Any]:
    """Plan, limits and this month's usage, for the plan page and the meters."""
    plan = await plan_for(conn, account_id)
    period = await _period(conn)
    rows = {r["metric"]: r["used"] for r in await db.fetch_all(
        conn, "SELECT metric, used FROM payment.usage WHERE account_id = :a AND period = :p", {"a": account_id, "p": period})}
    resets = await db.fetch_val(conn, "SELECT (date_trunc('month', now() AT TIME ZONE 'UTC') + interval '1 month') "
                                      "AT TIME ZONE 'UTC'")
    meters = {}
    for m in METRICS:
        lim = limit_of(plan, m)
        used = int(rows.get(m, 0))
        meters[m] = {"used": used, "limit": lim, "left": None if lim is None else max(0, lim - used)}
    return {"plan": plan, "period": period, "resets_at": resets, "meters": meters}


async def require(conn: AsyncConnection, account_id: uuid.UUID | str, metric: Metric) -> None:
    """Raise QuotaExceeded now if nothing is left (before turning on something that will use it)."""
    left = await remaining(conn, account_id, metric)
    if left is not None and left <= 0:
        plan = await plan_for(conn, account_id)
        raise QuotaExceeded("this month's allowance on your plan is used up", details={
            "metric": metric, "limit": limit_of(plan, metric), "plan": plan.get("key")})


async def remaining(conn: AsyncConnection, account_id: uuid.UUID | str, metric: Metric) -> int | None:
    lim = limit_of(await plan_for(conn, account_id), metric)
    if lim is None:
        return None
    used = await db.fetch_val(conn, "SELECT used FROM payment.usage WHERE account_id = :a AND metric = :m AND period = "
                                    "date_trunc('month', now() AT TIME ZONE 'UTC')::date", {"a": account_id, "m": metric})
    return max(0, lim - int(used or 0))


async def consume(conn: AsyncConnection, account_id: uuid.UUID | str, metric: Metric, *, ref: str, amount: int = 1,
                  strict: bool = False) -> bool:
    """Count `amount` against this month's allowance. True when allowed (or already counted for `ref`)."""
    if amount <= 0:
        return True
    period = await _period(conn)
    if await db.fetch_val(conn, "SELECT 1 FROM payment.usage_events WHERE account_id = :a AND metric = :m AND ref = :r",
                          {"a": account_id, "m": metric, "r": ref}):
        return True
    plan = await plan_for(conn, account_id)
    lim = limit_of(plan, metric)
    await db.execute(conn, "INSERT INTO payment.usage (account_id, metric, period) VALUES (:a, :m, :p) ON CONFLICT DO NOTHING",
                     {"a": account_id, "m": metric, "p": period})
    used = int(await db.fetch_val(conn, "SELECT used FROM payment.usage WHERE account_id = :a AND metric = :m AND period = :p "
                                        "FOR UPDATE", {"a": account_id, "m": metric, "p": period}) or 0)
    if lim is not None and used + amount > lim:
        await alert(conn, account_id, metric, period)
        if strict:
            raise QuotaExceeded("this month's allowance on your plan is used up", details={
                "metric": metric, "limit": lim, "used": used, "plan": plan.get("key")})
        return False
    inserted = await db.fetch_val(
        conn, "INSERT INTO payment.usage_events (account_id, metric, period, amount, ref) VALUES (:a, :m, :p, :n, :r) "
              "ON CONFLICT (account_id, metric, ref) DO NOTHING RETURNING id",
        {"a": account_id, "m": metric, "p": period, "n": amount, "r": ref})
    if inserted:
        await db.execute(conn, "UPDATE payment.usage SET used = used + :n, updated_at = now() WHERE account_id = :a "
                               "AND metric = :m AND period = :p", {"a": account_id, "m": metric, "p": period, "n": amount})
    return True


async def alert(conn: AsyncConnection, account_id: uuid.UUID | str, metric: str, period: Any) -> None:
    """Tell the account once a month per metric that the allowance ran out (bell + sound + email)."""
    from vendii.modules.notify.service import notify

    first = await db.fetch_val(conn, "INSERT INTO payment.quota_alerts (account_id, metric, period) VALUES (:a, :m, :p) "
                                     "ON CONFLICT DO NOTHING RETURNING 1", {"a": account_id, "m": metric, "p": period})
    if first:
        await notify(conn, account_id=account_id, kind="quota_reached", title_key="notify.quota_reached",
                     params={"metric": metric}, link="/account/plan")
