"""Telling applicants when a company moves them to another stage.

The company's clicks are not sent one by one. A few minutes after the last move on an application, the worker
tells the applicant where they stand now, if that is news: a quick run of moves sends one notification, and an
undo sends none. Moving someone forward, or closing their application, is news; moving them back to an earlier
stage is not (they keep what they were last told), and neither is the applicant's own withdrawal.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.logging import log

SETTLE_MINUTES = 5
BATCH = 100
# How far along each stage is. Rejected and withdrawn rank below every open stage, so reopening an application
# after a rejection is news again.
RANK = {"rejected": -1, "withdrawn": -1, "applied": 0, "shortlisted": 1, "interview": 2, "offer": 3, "hired": 4}
NEWS = ("shortlisted", "interview", "offer", "hired", "rejected")
EMAIL_KIND = "job_update"
LINK = "/account/applications"


def is_news(status: str, told: str) -> bool:
    """Whether moving from the stage the applicant was last told about to `status` is worth telling them."""
    if status == told or status not in NEWS:
        return False
    return status == "rejected" or RANK[status] > RANK.get(told, 0)


DUE_SQL = """
SELECT j.id, j.status, j.notified_status, j.applicant_account_id, l.title, l.public_code AS code,
       l.deleted_at IS NOT NULL AS gone, coalesce(o.trade_name, a.display_name) AS company
  FROM listing.job_applications j
  JOIN listing.listings l ON l.id = j.listing_id
  JOIN identity.accounts a ON a.id = l.account_id
  LEFT JOIN identity.organizations o ON o.id = a.organization_id
 WHERE j.status <> j.notified_status
   AND j.status_changed_at <= now() - make_interval(mins => :settle)
 ORDER BY j.status_changed_at
 LIMIT :lim
   FOR UPDATE OF j SKIP LOCKED
"""


async def tick(conn: AsyncConnection) -> int:
    """Tell applicants about the stages that settled. Returns how many were told."""
    from vendii.config import get_settings
    from vendii.modules.notify.service import notify

    rows = await db.fetch_all(conn, DUE_SQL, {"settle": SETTLE_MINUTES, "lim": BATCH})
    told = 0
    for r in rows:
        await db.execute(conn, "UPDATE listing.job_applications SET notified_status = :s WHERE id = :id",
                         {"s": r["status"], "id": r["id"]})
        if r["gone"] or not is_news(r["status"], r["notified_status"]):
            continue
        params = {"title": r["title"], "company": r["company"] or ""}
        await notify(conn, account_id=r["applicant_account_id"], kind=f"job_{r['status']}",
                     title_key=f"notify.job_{r['status']}", params=params, link=LINK)
        told += 1
        await _email(conn, get_settings(), r["applicant_account_id"], r["id"], r["status"], params)
    return told


async def _email(conn: AsyncConnection, settings: Any, account_id: uuid.UUID, application_id: uuid.UUID,
                 status: str, params: dict[str, Any]) -> None:
    """Best effort: the notification is already stored, a mail that cannot go out never holds the others back.
    One email kind for every stage (so one switch turns them off); the copy picks its stage by "variant"."""
    from vendii.modules.notify.service import email_account

    try:
        async with conn.begin_nested():
            await email_account(conn, settings, account_id, EMAIL_KIND, {**params, "variant": status}, LINK)
    except Exception as exc:
        log.warning("job_update_email_failed", application=str(application_id), error=str(exc)[:200])
