"""Read platform settings managed in the Owner Dashboard (admin.settings), with safe defaults."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db


async def setting(conn: AsyncConnection, key: str, default: Any) -> Any:
    value = await db.fetch_val(conn, "SELECT value FROM admin.settings WHERE key = :k", {"k": key})
    return default if value is None else value


async def setting_int(conn: AsyncConnection, key: str, default: int, *, lo: int = 0, hi: int = 10**9) -> int:
    try:
        return max(lo, min(hi, int(await setting(conn, key, default))))
    except (TypeError, ValueError):
        return default
