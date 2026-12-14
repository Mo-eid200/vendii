"""Read platform settings managed in the Owner Dashboard (admin.settings), with safe defaults."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.context import Actor


async def setting(conn: AsyncConnection, key: str, default: Any) -> Any:
    value = await db.fetch_val(conn, "SELECT value FROM admin.settings WHERE key = :k", {"k": key})
    return default if value is None else value


async def setting_int(conn: AsyncConnection, key: str, default: int, *, lo: int = 0, hi: int = 10**9) -> int:
    try:
        return max(lo, min(hi, int(await setting(conn, key, default))))
    except (TypeError, ValueError):
        return default


async def launch_discount(conn: AsyncConnection, area: str) -> dict[str, Any]:
    """The launch offer for an area ('promotions' or 'marketing'): {pct, until} while it runs, pct 0 otherwise.
    Read with the database clock so every server agrees on when it ends."""
    pct = await setting_int(conn, f"{area}.launch_discount_pct", 0, lo=0, hi=90)
    until = await setting(conn, f"{area}.launch_discount_until", None)
    if not pct:
        return {"pct": 0, "until": None}
    if until:
        running = await db.fetch_val(conn, "SELECT now() < CAST(:u AS timestamptz)", {"u": str(until)})
        if not running:
            return {"pct": 0, "until": None}
    return {"pct": pct, "until": str(until) if until else None}


async def test_payments_allowed(is_prod: bool, actor: Actor | None) -> bool:
    """Test payments (no money moves) run everywhere except production. On the live site the owner can open them
    (Settings → payments.allow_test_in_production) so the team can try the paid flows before a real gateway is
    live, but only for staff: a customer never gets a paid feature without paying."""
    if not is_prod:
        return True
    if actor is None or not actor.is_staff:
        return False
    from vendii.core import db

    async with db.read_only() as conn:
        return str(await setting(conn, "payments.allow_test_in_production", False)).lower() == "true"
