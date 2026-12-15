"""What happened to every email we sent, and the addresses we stopped writing to.

send_email() records each message (sent / failed / suppressed). Resend tells us the rest through the same
webhook that brings incoming mail: delivered, delayed, bounced, complained. A hard bounce or a spam complaint puts
the address on the suppression list: we stop sending it anything except sign-in codes (someone fixing their
address must still be able to sign in), which protects the domain's sending reputation.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import RequestContext
from vendii.core.logging import log
from vendii.core.outbox import audit

ALWAYS_SEND = {"otp", "verify_email", "password_reset", "sign_in"}   # never suppressed
STATUS_BY_EVENT = {"email.sent": "sent", "email.delivered": "delivered", "email.delivery_delayed": "delayed",
                   "email.bounced": "bounced", "email.complained": "complained", "email.failed": "failed"}


async def suppressed(to: str, kind: str | None) -> bool:
    if (kind or "") in ALWAYS_SEND:
        return False
    try:
        async with db.read_only() as conn:
            return bool(await db.fetch_val(conn, "SELECT 1 FROM notify.email_suppressions WHERE email = :e", {"e": to}))
    except Exception:  # the log is a help, never a reason not to send
        return False


async def record(to: str, subject: str, kind: str | None, *, provider_id: str | None, status: str,
                 error: str | None = None) -> None:
    try:
        async with db.engine().begin() as conn:
            await db.execute(conn, """
                INSERT INTO notify.email_log (to_email, subject, kind, provider_id, status, error)
                VALUES (:t, :s, :k, :p, :st, :e) ON CONFLICT (provider_id) DO NOTHING""",
                             {"t": to, "s": subject[:300], "k": kind, "p": provider_id, "st": status, "e": error})
    except Exception as exc:
        log.warning("email_log_write_failed", error=str(exc)[:200])


async def delivery_event(event: dict[str, Any]) -> bool:
    """A Resend delivery webhook: move the logged message on, and suppress the address after a hard bounce or a
    complaint. Returns whether it was a delivery event (as opposed to incoming mail)."""
    status = STATUS_BY_EVENT.get(str(event.get("type")))
    if status is None:
        return False
    data = event.get("data") or {}
    email_id = data.get("email_id") or data.get("id")
    to = data.get("to")
    to_email = (to[0] if isinstance(to, list) and to else to) or None
    bounce = data.get("bounce") or {}
    hard = status == "bounced" and str(bounce.get("type", "Permanent")).lower() in {"permanent", "hard", ""}
    async with db.engine().begin() as conn:
        if email_id:
            await db.execute(conn, """
                UPDATE notify.email_log SET status = :s, error = coalesce(:e, error)
                 WHERE provider_id = :p AND status NOT IN ('bounced', 'complained')""",
                             {"s": status, "p": email_id, "e": (bounce.get("message") or None) if status == "bounced" else None})
        if to_email and (hard or status == "complained"):
            await db.execute(conn, """
                INSERT INTO notify.email_suppressions (email, reason, detail) VALUES (:e, :r, :d)
                ON CONFLICT (email) DO NOTHING""",
                             {"e": to_email, "r": "complained" if status == "complained" else "bounced",
                              "d": str(bounce.get("message") or "")[:300] or None})
    return True


async def staff_view(*, q: str | None, status: str | None) -> dict[str, Any]:
    where, params = ["true"], {}
    if q:
        where.append("(to_email ILIKE :q OR subject ILIKE :q OR kind ILIKE :q)")
        params["q"] = f"%{q}%"
    if status:
        where.append("status = :st")
        params["st"] = status
    w = " AND ".join(where)
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, f"SELECT id, to_email::text AS to_email, subject, kind, status, error, created_at, "
                                        f"updated_at FROM notify.email_log WHERE {w} ORDER BY created_at DESC LIMIT 300", params)
        counts = await db.fetch_all(conn, "SELECT status, count(*) AS n FROM notify.email_log "
                                          "WHERE created_at > now() - interval '7 days' GROUP BY status")
        supp = await db.fetch_all(conn, "SELECT email::text AS email, reason, detail, created_at FROM notify.email_suppressions "
                                        "ORDER BY created_at DESC LIMIT 300")
    return {"items": [dict(r) for r in rows], "last_7_days": {r["status"]: r["n"] for r in counts},
            "suppressed": [dict(r) for r in supp]}


async def unsuppress(ctx: RequestContext, email: str) -> dict[str, Any]:
    async with db.transaction(ctx) as conn:
        gone = await db.fetch_val(conn, "DELETE FROM notify.email_suppressions WHERE email = :e RETURNING email", {"e": email})
        if gone:
            await audit(conn, ctx, action="email.unsuppress", target_type="email", target_id=None, after={"email": email})
    return {"removed": bool(gone)}


async def cleanup(conn: AsyncConnection) -> None:
    from vendii.core.platform_settings import setting_int

    days = await setting_int(conn, "notify.email_log_days", 180, hi=3650)
    await db.execute(conn, "DELETE FROM notify.email_log WHERE created_at < now() - make_interval(days => :d)", {"d": days})
