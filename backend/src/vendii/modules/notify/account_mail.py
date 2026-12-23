"""Emails about the account itself and the moments around it, sent by the event worker (workers/consumers.py):
welcome, security alerts, a colleague joining the team, a listing marked sold or rented, a new job applicant."""

from __future__ import annotations

from typing import Any

from vendii.core import db

ACCOUNT_MAIL_EVENTS = frozenset({"identity.user_registered", "identity.email_verified", "identity.security_changed",
                                 "identity.session_reuse_detected", "identity.member_added", "listing.sold",
                                 "listing.rented", "job.application_received"})


async def account_mail(settings: Any, ev: Any) -> None:
    """Emails about the account itself and the moments around it: welcome, security alerts, a colleague joining the
    team, a listing marked sold or rented, a new job applicant. Each is sent at most once per event (the worker
    retries a failed event, so the email log is checked where a resend would be wrong)."""
    from datetime import UTC, datetime

    from vendii.modules.notify.service import email_account, email_user

    async with db.engine().begin() as conn:
        if ev.type == "identity.email_verified":
            # A company may have invited this address before the account existed: show it in their notifications.
            from vendii.modules.identity.business import notify_pending_invites

            await notify_pending_invites(conn, ev.aggregate_id)
        if ev.type in {"identity.user_registered", "identity.email_verified"}:
            # A welcome, once, and only to an address its owner proved (anyone can type someone else's email).
            u = await db.fetch_one(
                conn, "SELECT u.email::text AS email, u.email_verified_at IS NOT NULL AS verified, a.display_name "
                      "FROM identity.users u LEFT JOIN identity.accounts a ON a.user_id = u.id AND a.kind = 'individual' "
                      "WHERE u.id = :u", {"u": ev.aggregate_id})
            if not u or not u["email"] or not u["verified"]:
                return
            if await db.fetch_val(conn, "SELECT 1 FROM notify.email_log WHERE kind = 'welcome' AND to_email = :e "
                                        "AND status <> 'failed'", {"e": u["email"]}):
                return
            name = (u["display_name"] or "").strip()
            name = "" if name == "VENDII user" else name
            await email_user(conn, settings, ev.aggregate_id, "welcome", {"name": name, "variant": "" if name else "anon"},
                             "/", name=name or None)
            return
        if ev.type in {"identity.security_changed", "identity.session_reuse_detected"}:
            change = "session_reuse" if ev.type == "identity.session_reuse_detected" else str(ev.payload.get("change", ""))
            when = datetime.now(UTC).strftime("%d %b %Y, %H:%M UTC")
            await email_user(conn, settings, ev.aggregate_id, "security_alert", {"variant": change},
                             "/login" if change == "session_reuse" else "/account/security", details=[("when", when)])
            return
        if ev.type == "identity.member_added":
            member = await db.fetch_one(
                conn, "SELECT coalesce(a.display_name, u.email::text) AS name, m.role, m.work_email::text AS work_email "
                      "FROM identity.users u LEFT JOIN identity.accounts a ON a.user_id = u.id AND a.kind = 'individual' "
                      "LEFT JOIN identity.organization_members m ON m.user_id = u.id AND m.organization_id = "
                      "(SELECT organization_id FROM identity.accounts WHERE id = :acc) WHERE u.id = CAST(:u AS uuid)",
                {"u": ev.payload.get("user_id"), "acc": ev.aggregate_id})
            if member:
                company = str(ev.payload.get("business") or "")
                await email_account(conn, settings, ev.aggregate_id, "team_joined",
                                    {"name": member["name"] or "", "company": company}, "/account/business/team",
                                    details=[("member", member["name"] or ""), ("role", str(member["role"] or "")),
                                             ("work_email", member["work_email"] or "")],
                                    exclude_user=ev.payload.get("user_id"))
            return
        if ev.type in {"listing.sold", "listing.rented"}:
            from vendii.core.platform_settings import setting_int

            row = await db.fetch_one(conn, "SELECT account_id, title, public_code FROM listing.listings WHERE id = :id",
                                     {"id": ev.aggregate_id})
            if row:
                days = await setting_int(conn, "listing.sold_purge_days", 15, lo=1, hi=365)
                await email_account(conn, settings, row["account_id"], "listing_closed",
                                    {"title": row["title"], "days": days,
                                     "variant": "rented" if ev.type == "listing.rented" else ""},
                                    "/account/listings", details=[("listing", row["title"]), ("code", row["public_code"])])
            return
        if ev.type == "job.application_received":
            row = await db.fetch_one(
                conn, "SELECT l.account_id, l.title, a.display_name AS name, j.match_score, j.needs_visa "
                      "FROM listing.job_applications j JOIN listing.listings l ON l.id = j.listing_id "
                      "JOIN identity.accounts a ON a.id = j.applicant_account_id WHERE j.id = CAST(:id AS uuid)",
                {"id": ev.payload.get("application_id")})
            if row:
                facts = [("applicant", row["name"] or ""), ("job", row["title"])]
                if row["match_score"] is not None:
                    facts.append(("match", f"{int(row['match_score'])}%"))
                await email_account(conn, settings, row["account_id"], "job_application",
                                    {"name": row["name"] or "", "title": row["title"]},
                                    f"/account/listings/{ev.aggregate_id}/applicants", details=facts)
            return
