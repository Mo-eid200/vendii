"""Feature flag evaluation (pure). Rules: {"countries": [...], "account_ids": [...], "percent": 0-100}."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any


def enabled(key: str, flag_on: bool, rules: Mapping[str, Any] | None, *, country: str | None,
            account_id: str | None) -> bool:
    if not flag_on:
        return False
    rules = rules or {}
    if account_id and account_id in (rules.get("account_ids") or []):
        return True  # explicit allow-list wins (beta testers, staff)
    countries = rules.get("countries")
    if countries and country not in countries:
        return False
    percent = rules.get("percent")
    if percent is None or percent >= 100:
        return True
    if percent <= 0 or not account_id:
        return False
    # Stable bucket per (flag, account): the same user keeps the same answer as percent grows.
    bucket = int.from_bytes(hashlib.sha256(f"{key}:{account_id}".encode()).digest()[:4], "big") % 100
    return bool(bucket < percent)


async def flag_on(conn: Any, key: str, *, country: str | None, account_id: Any, default: bool = False) -> bool:
    """Evaluate one flag from the database (unknown flags fall back to `default`)."""
    from vendii.core import db

    row = await db.fetch_one(conn, "SELECT enabled, rules FROM admin.feature_flags WHERE key = :k", {"k": key})
    if row is None:
        return default
    return enabled(key, row["enabled"], row["rules"], country=country, account_id=str(account_id) if account_id else None)
