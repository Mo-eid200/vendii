"""Staff permissions come from the database, never from the access token alone.

The token's `staff` claim only says "look this user up": a role change or removal takes effect at once, and staff
powers need a session that passed the second factor when the dashboard asks for one (admin.require_mfa).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db


@dataclass(frozen=True, slots=True)
class StaffGrant:
    permissions: frozenset[str]
    countries: frozenset[str] | None      # None = every country
    require_mfa: bool
    has_factor: bool


async def load_staff(conn: AsyncConnection, user_id: uuid.UUID) -> StaffGrant | None:
    """The user's live staff grant, or None when they are not staff (any more)."""
    from vendii.core.platform_settings import setting

    rows = await db.fetch_all(
        conn, "SELECT r.permissions, m.country_scope FROM admin.staff_members m "
              "JOIN admin.staff_roles r ON r.key = m.role_key WHERE m.user_id = :u", {"u": user_id})
    if not rows:
        return None
    require_mfa = str(await setting(conn, "admin.require_mfa", True)).lower() not in {"false", "0", "no"}
    has_factor = bool(await db.fetch_val(conn, "SELECT 1 FROM identity.mfa_factors WHERE user_id = :u "
                                               "AND kind = 'totp' AND verified_at IS NOT NULL", {"u": user_id}))
    scopes = [r["country_scope"] for r in rows]
    countries = None if any(s is None for s in scopes) else frozenset(c.strip() for s in scopes for c in s)
    return StaffGrant(permissions=frozenset(p for r in rows for p in r["permissions"]), countries=countries,
                      require_mfa=require_mfa, has_factor=has_factor)
