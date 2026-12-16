"""How long a listing stays up, and what happens as it runs out.

Free listings run 30 days, listings from accounts with a paid plan run 6 months (both platform settings).
A listing marked sold or rented is removed on its own after 15 days (a platform setting too).
A few days before the end the owner gets a notification and an email with a one-click renew link;
at the end the listing leaves search, and after a short grace period it is removed for good (archived),
unless the owner renewed it.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.outbox import emit
from vendii.core.platform_settings import setting_int


async def has_paid_plan(conn: AsyncConnection, account_id: uuid.UUID | str) -> bool:
    return bool(await db.fetch_val(
        conn, "SELECT 1 FROM payment.subscriptions s JOIN payment.plans p ON p.key = s.plan_key WHERE s.account_id = :a "
              "AND s.status IN ('trialing','active','past_due') AND s.current_period_end > now() AND p.price_amount > 0 "
              "LIMIT 1", {"a": account_id}))


async def lifetime_days(conn: AsyncConnection, account_id: uuid.UUID | str, sector_key: str | None,
                        default_days: int = 30) -> int:
    """Days a listing stays up when it goes live (or is renewed) now."""
    if await has_paid_plan(conn, account_id):
        return await setting_int(conn, "listing.subscriber_expiry_days", 180, lo=1, hi=730)
    days = await setting_int(conn, "listing.default_expiry_days", default_days, lo=1, hi=365)
    if sector_key:  # a sector can run its own length (job posts)
        days = await setting_int(conn, f"listing.expiry_days.{sector_key}", days, lo=1, hi=365)
    return days


async def tick(conn: AsyncConnection) -> int:
    """Remind, expire, remove. The worker runs this every few minutes under an advisory lock."""
    from vendii.config import get_settings
    from vendii.modules.notify.service import email_account, notify

    settings = get_settings()
    remind_days = await setting_int(conn, "listing.expiry_reminder_days", 3, lo=0, hi=30)
    purge_days = await setting_int(conn, "listing.expired_purge_days", 7, lo=0, hi=365)

    due = await db.fetch_all(
        conn, "UPDATE listing.listings SET expiry_reminded_at = now() WHERE status = 'active' "
              "AND expiry_reminded_at IS NULL AND expires_at > now() AND expires_at < now() + make_interval(days => :d) "
              "RETURNING id, account_id, title, public_code, expires_at", {"d": remind_days})
    for r in due:
        params = {"title": r["title"], "days": max(1, round((r["expires_at"] - datetime.now(UTC)).total_seconds() / 86400)), "purge_days": purge_days}
        await notify(conn, account_id=r["account_id"], kind="listing_expiring", title_key="notify.listing_expiring",
                     params=params, link=f"/account/listings?renew={r['id']}")
        await email_account(conn, settings, r["account_id"], "listing_expiring", params, f"/account/listings?renew={r['id']}")

    expired = await db.fetch_all(
        conn, "UPDATE listing.listings SET status = 'expired', status_reason = 'expired' WHERE status = 'active' "
              "AND expires_at <= now() RETURNING id, account_id, title")
    for r in expired:
        await emit(conn, None, event_type="listing.expired", aggregate_type="listing", aggregate_id=r["id"], payload={})
        await notify(conn, account_id=r["account_id"], kind="listing_expired", title_key="notify.listing_expired",
                     params={"title": r["title"], "purge_days": purge_days}, link=f"/account/listings?renew={r['id']}")
        await email_account(conn, settings, r["account_id"], "listing_expired",
                            {"title": r["title"], "purge_days": purge_days}, f"/account/listings?renew={r['id']}")

    removed = await db.fetch_all(
        conn, "UPDATE listing.listings SET status = 'archived', status_reason = 'expired_removed' WHERE status = 'expired' "
              "AND expires_at <= now() - make_interval(days => :d) RETURNING id", {"d": purge_days})
    for r in removed:
        await emit(conn, None, event_type="listing.archived", aggregate_type="listing", aggregate_id=r["id"],
                   payload={"reason": "expired_removed"})

    # Sold or rented: the owner keeps it in their list for a while (to see it went, to answer last messages),
    # then it leaves the site on its own.
    sold_days = await setting_int(conn, "listing.sold_purge_days", 15, lo=1, hi=365)
    closed = await db.fetch_all(
        conn, "UPDATE listing.listings l SET status = 'archived', status_reason = 'sold_removed' "
              "WHERE l.status IN ('sold','rented') AND coalesce((SELECT max(h.changed_at) FROM listing.status_history h "
              "WHERE h.listing_id = l.id AND h.to_status IN ('sold','rented')), l.updated_at) "
              "<= now() - make_interval(days => :d) RETURNING l.id", {"d": sold_days})
    for r in closed:
        await emit(conn, None, event_type="listing.archived", aggregate_type="listing", aggregate_id=r["id"],
                   payload={"reason": "sold_removed"})
    return len(due) + len(expired) + len(removed) + len(closed)

