"""Push notifications to every device behind an account: browsers via Web Push (VAPID), and the mobile
apps via Expo push tokens once they ship. Best effort: a device that is gone (404/410) is forgotten,
one that keeps failing is dropped after a few tries; the notification itself is already stored."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.logging import log

EXPO_URL = "https://exp.host/--/api/v2/push/send"
MAX_FAILURES = 5
# The browsers' own push services (Chrome/Edge/Opera, Firefox, Safari, legacy Edge). The server POSTs to the
# endpoint a browser gives it, so any other host would let a caller point our sender at an address of its choosing.
PUSH_SERVICE_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "push.services.mozilla.com",
                      "push.apple.com", "notify.windows.com")


def is_push_service(endpoint: str) -> bool:
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(endpoint)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return False
    return (parts.scheme == "https" and port in (None, 443) and not parts.username and not parts.password
            and any(host == h or host.endswith("." + h) for h in PUSH_SERVICE_HOSTS))

# The people behind an account: the person, or an organisation's owners, admins and managers.
RECIPIENTS_SQL = (
    "SELECT u.id, u.locale FROM identity.accounts a JOIN identity.users u ON u.id = a.user_id "
    "WHERE a.id = :a AND u.status = 'active' "
    "UNION SELECT u.id, u.locale FROM identity.accounts a "
    "JOIN identity.organization_members m ON m.organization_id = a.organization_id AND m.removed_at IS NULL "
    "AND m.role IN ('owner','admin','manager') JOIN identity.users u ON u.id = m.user_id "
    "WHERE a.id = :a AND u.status = 'active'"
)


def enabled(settings: Any) -> bool:
    return bool(settings.vapid_public_key and settings.vapid_private_key.get_secret_value())


async def send_to_account(conn: AsyncConnection, settings: Any, account_id: uuid.UUID | str, message: dict[str, Any]) -> int:
    """message: {id, kind, title_key, params, link}. Each device gets it in its owner's language."""
    users = await db.fetch_all(conn, RECIPIENTS_SQL, {"a": account_id})
    sent = 0
    for u in users:
        subs = await db.fetch_all(conn, "SELECT id, platform, endpoint, p256dh, auth FROM notify.push_subscriptions "
                                        "WHERE user_id = :u", {"u": u["id"]})
        for s in subs:
            payload = {**message, "locale": u["locale"] or "en", "account_id": str(account_id)}
            ok, gone = await _deliver(settings, s, payload)
            if gone or (not ok and await _bump_failure(conn, s["id"]) >= MAX_FAILURES):
                await db.execute(conn, "DELETE FROM notify.push_subscriptions WHERE id = :id", {"id": s["id"]})
            elif ok:
                sent += 1
                await db.execute(conn, "UPDATE notify.push_subscriptions SET failures = 0, last_sent_at = now() "
                                       "WHERE id = :id", {"id": s["id"]})
    return sent


async def _bump_failure(conn: AsyncConnection, sub_id: uuid.UUID) -> int:
    return int(await db.fetch_val(conn, "UPDATE notify.push_subscriptions SET failures = failures + 1 WHERE id = :id "
                                        "RETURNING failures", {"id": sub_id}) or 0)


async def _deliver(settings: Any, sub: dict[str, Any], payload: dict[str, Any]) -> tuple[bool, bool]:
    """Returns (delivered, gone_for_good)."""
    if sub["platform"] == "web":
        if not enabled(settings):
            return False, False
        if not is_push_service(sub["endpoint"]):
            return False, True  # stored before the host check existed: forget it
        return await asyncio.to_thread(_web_push, settings, sub, payload)
    if sub["platform"] == "expo":
        return await _expo_push(sub, payload)
    return False, False  # fcm/apns: reserved for native builds


def _web_push(settings: Any, sub: dict[str, Any], payload: dict[str, Any]) -> tuple[bool, bool]:
    from pywebpush import WebPushException, webpush  # type: ignore[import-untyped]

    try:
        webpush(subscription_info={"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
                data=json.dumps(payload, default=str), vapid_private_key=settings.vapid_private_key.get_secret_value(),
                vapid_claims={"sub": settings.vapid_subject}, ttl=24 * 3600, timeout=8)
        return True, False
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        log.info(f"web_push_failed status={status}")
        return False, status in {404, 410}
    except Exception as exc:  # network trouble: try again next time
        log.info(f"web_push_error reason={exc}")
        return False, False


async def _expo_push(sub: dict[str, Any], payload: dict[str, Any]) -> tuple[bool, bool]:
    import httpx

    body = {"to": sub["endpoint"], "data": payload, "sound": "default", "title": "VENDII",
            "body": payload.get("text") or "", "priority": "high"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0)) as client:
            r = await client.post(EXPO_URL, json=body)
        data = r.json().get("data") or {}
        if data.get("status") == "error":
            return False, (data.get("details") or {}).get("error") == "DeviceNotRegistered"
        return r.status_code == 200, False
    except Exception as exc:
        log.info(f"expo_push_error reason={exc}")
        return False, False
