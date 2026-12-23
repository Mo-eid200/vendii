"""Which emails a person gets, and the one-click way out of them.

Codes, invoices and account security always go out. Everything else (messages, offers, saved searches, listing
reminders) can be turned off one by one, or all at once, from Settings or from the link at the foot of each email.
That link carries a signed token, so it works without signing in and only for the person it was sent to.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.config import Settings
from vendii.core import db
from vendii.core.errors import ValidationFailed

# Emails a person may switch off. The rest (codes, invoices, credit notes, security alerts, team invitations) are
# part of using an account.
OPTIONAL = ("new_message", "team_message", "offer_received", "confirm_needed", "deal_agreed", "saved_search_match",
            "listing_expiring", "listing_expired", "listing_published", "listing_in_review", "job_update",
            "job_application", "team_joined", "listing_closed", "news")
# Off until the person turns them on: news and offers (announcements) are sent only with consent.
OPT_IN = ("news",)
ALL = "*"


def _sign(settings: Settings, user_id: str, kind: str) -> str:
    msg = f"unsubscribe:{user_id}:{kind}".encode()
    return hmac.new(settings.trust_hmac_key.get_secret_value().encode(), msg, hashlib.sha256).hexdigest()[:32]


def token(settings: Settings, user_id: uuid.UUID | str, kind: str) -> str:
    """user.kind.signature: names the person and the email it came with, nothing a stranger could use."""
    return f"{user_id}.{kind}.{_sign(settings, str(user_id), kind)}"


def read_token(settings: Settings, value: str) -> tuple[uuid.UUID, str]:
    try:
        uid, kind, sig = value.strip().split(".", 2)
        user_id = uuid.UUID(uid)
    except ValueError as exc:
        raise ValidationFailed("this unsubscribe link is not valid", code="bad_unsubscribe_link") from exc
    if (kind != ALL and kind not in OPTIONAL) or not hmac.compare_digest(sig, _sign(settings, str(user_id), kind)):
        raise ValidationFailed("this unsubscribe link is not valid", code="bad_unsubscribe_link")
    return user_id, kind


async def wants_email(conn: AsyncConnection, user_id: Any, kind: str) -> bool:
    if kind not in OPTIONAL:
        return True
    rows = await db.fetch_all(conn, "SELECT kind, channels FROM notify.preferences WHERE user_id = :u AND kind IN (:k, '*')",
                              {"u": user_id, "k": kind})
    if kind in OPT_IN and not any(r["kind"] == kind and "email" in r["channels"] for r in rows):
        return False
    return all("email" in r["channels"] for r in rows)


async def get(conn: AsyncConnection, user_id: Any) -> dict[str, Any]:
    rows = {r["kind"]: r["channels"] for r in await db.fetch_all(
        conn, "SELECT kind, channels FROM notify.preferences WHERE user_id = :u", {"u": user_id})}
    return {"all": "email" in rows.get(ALL, ["email"]),
            "kinds": {k: "email" in rows.get(k, [] if k in OPT_IN else ["email"]) for k in OPTIONAL}}


async def set_email(conn: AsyncConnection, user_id: Any, kind: str, on: bool) -> None:
    """Turn one kind of email (or, with "*", every optional email) on or off; other channels keep their setting."""
    if kind != ALL and kind not in OPTIONAL:
        raise ValidationFailed("this email cannot be turned off", code="email_required_kind")
    await db.execute(
        conn, "INSERT INTO notify.preferences (user_id, kind, channels) VALUES (:u, :k, "
              "CASE WHEN :on THEN ARRAY['in_app','push','email'] ELSE ARRAY['in_app','push'] END) "
              "ON CONFLICT (user_id, kind) DO UPDATE SET channels = CASE WHEN :on "
              "THEN (SELECT array_agg(DISTINCT c) FROM unnest(notify.preferences.channels || ARRAY['email']) c) "
              "ELSE array_remove(notify.preferences.channels, 'email') END",
        {"u": user_id, "k": kind, "on": on})
