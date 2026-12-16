"""In-app notifications + realtime fan-out. Text is rendered client-side from title_key + params,
so one stored row reads correctly in the recipient's own language."""

from __future__ import annotations

import uuid
from typing import Any

import orjson
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.redis import REALTIME_CHANNEL, redis


async def push_realtime(account_id: uuid.UUID | str, event: dict[str, Any]) -> None:
    await redis().publish(REALTIME_CHANNEL.format(account_id=account_id), orjson.dumps(event, default=str).decode())


async def notify(conn: AsyncConnection, *, account_id: uuid.UUID | str, kind: str, title_key: str,
                 params: dict[str, Any] | None = None, link: str | None = None,
                 dedupe_window_s: int = 0) -> uuid.UUID | None:
    if dedupe_window_s and await db.fetch_val(
        conn, "SELECT 1 FROM notify.notifications WHERE account_id = :a AND kind = :k AND link IS NOT DISTINCT FROM :l "
              "AND read_at IS NULL AND created_at > now() - make_interval(secs => :w)",
        {"a": account_id, "k": kind, "l": link, "w": dedupe_window_s}):
        return None
    nid = await db.fetch_val(
        conn, "INSERT INTO notify.notifications (account_id, kind, title_key, params, link, channels_sent) "
              "VALUES (:a, :k, :t, CAST(:p AS jsonb), :l, '{in_app}') RETURNING id",
        {"a": account_id, "k": kind, "t": title_key, "p": db.jsonb(params or {}), "l": link})
    # Phones and browsers with push turned on get it too (the worker sends it after this commits).
    from vendii.core.outbox import emit

    await emit(conn, None, event_type="notification.created", aggregate_type="account", aggregate_id=uuid.UUID(str(account_id)),
               payload={"notification_id": str(nid), "kind": kind, "title_key": title_key, "params": params or {},
                        "link": link})
    # Every notification also arrives live, so the bell, the badge and the sound update at once.
    try:
        await push_realtime(account_id, {"type": "notification", "id": str(nid), "kind": kind, "title_key": title_key,
                                         "params": params or {}, "link": link})
    except Exception as exc:  # a live push is a bonus; the notification is already stored
        from vendii.core.logging import log

        log.info(f"notification_push_skipped reason={exc}")
    return uuid.UUID(str(nid))


async def email_account(conn: AsyncConnection, settings: Any, account_id: uuid.UUID | str, template: str,
                        params: dict[str, Any], link_path: str | None = None) -> bool:
    """Email the people behind an account (a person, or an organisation's owners/admins) in their language.
    Skips users without an email, deleted users, and users who turned email off for this kind."""
    from vendii.modules.notify.channels import ChannelUnavailable, send_email
    from vendii.modules.notify.templates import render

    rows = await db.fetch_all(
        conn,
        "SELECT u.id, u.email::text AS email, u.locale FROM identity.accounts a "
        "JOIN identity.users u ON u.id = a.user_id WHERE a.id = :a AND u.email IS NOT NULL AND u.status = 'active' "
        "UNION SELECT u.id, u.email::text, u.locale FROM identity.accounts a "
        "JOIN identity.organization_members m ON m.organization_id = a.organization_id AND m.removed_at IS NULL "
        "AND m.role IN ('owner','admin','manager') JOIN identity.users u ON u.id = m.user_id "
        "WHERE a.id = :a AND u.email IS NOT NULL AND u.status = 'active'", {"a": account_id})
    sent = False
    from vendii.modules.notify import prefs

    for r in rows:
        if not await prefs.wants_email(conn, r["id"], template):
            continue
        overrides = {row["key"].split(".", 1)[1]: row["value"] for row in await db.fetch_all(
            conn, "SELECT key, value FROM i18n.ui_strings WHERE namespace = 'emails' AND locale = :l AND key LIKE :p "
                  "AND status = 'approved'", {"l": r["locale"], "p": f"{template}.%"})}
        url = f"{settings.public_web_url.rstrip('/')}/{r['locale']}{link_path}" if link_path else None
        unsubscribe = one_click = None
        if template in prefs.OPTIONAL:
            tok = prefs.token(settings, r["id"], template)
            unsubscribe = f"{settings.public_web_url.rstrip('/')}/{r['locale']}/unsubscribe?t={tok}"
            one_click = f"{settings.public_api_url.rstrip('/')}/v1/email/unsubscribe?t={tok}"
        mail = render(template, r["locale"], params, cta_url=url, overrides=overrides, unsubscribe_url=unsubscribe)
        try:
            await send_email(settings, to=r["email"], subject=mail.subject, html=mail.html, text=mail.text,
                             tags={"kind": template}, unsubscribe_url=one_click)
            sent = True
        except ChannelUnavailable:
            continue
    return sent
