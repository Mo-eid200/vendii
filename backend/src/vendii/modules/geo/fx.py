"""Daily exchange rates → geo.fx_rates, then re-normalise listing prices to EUR.

Without this, a listing priced in a non-EUR currency (lek, denar…) has no EUR price and silently
drops out of price filters and price sorting. The provider URL is a dashboard setting; the default
(open.er-api.com) is free, needs no key and covers ALL, MKD, RSD.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncConnection

from vendii.core import db
from vendii.core.logging import log
from vendii.core.platform_settings import setting


def rates_to_eur(payload: dict[str, Any], wanted: set[str]) -> dict[str, Decimal]:
    """Provider JSON (base EUR: 1 EUR = r units) → {currency: value of 1 unit in EUR}. Pure."""
    raw = payload.get("rates") or payload.get("conversion_rates") or {}
    out: dict[str, Decimal] = {}
    for cur in wanted:
        r = raw.get(cur)
        if cur == "EUR" or r in (None, 0):
            continue
        out[cur] = (Decimal(1) / Decimal(str(r))).quantize(Decimal("0.0000000001"))
    return out


async def refresh(conn: AsyncConnection) -> dict[str, Any]:
    url = await setting(conn, "fx.provider_url", "https://open.er-api.com/v6/latest/EUR")
    wanted = {r["code"] for r in await db.fetch_all(conn, "SELECT code FROM geo.currencies WHERE is_active")}
    async with httpx.AsyncClient(timeout=15) as client:
        res = await client.get(str(url))
        res.raise_for_status()
        rates = rates_to_eur(res.json(), wanted)
    today = date.today()
    for cur, rate in rates.items():
        await db.execute(conn, "INSERT INTO geo.fx_rates (base, quote, rate, as_of, source) VALUES (:b, 'EUR', :r, :d, :s) "
                               "ON CONFLICT (base, quote, as_of) DO UPDATE SET rate = EXCLUDED.rate",
                         {"b": cur, "r": rate, "d": today, "s": "auto"})
    updated = await renormalise(conn)
    log.info("fx_refreshed", currencies=len(rates), listings=updated)
    return {"currencies": len(rates), "listings": updated}


async def renormalise(conn: AsyncConnection) -> int:
    """Recompute price_eur_minor for non-EUR listings from the latest rate; reindex changed ones."""
    rows = await db.fetch_all(conn, """
        WITH latest AS (SELECT DISTINCT ON (base) base, rate FROM geo.fx_rates WHERE quote = 'EUR' ORDER BY base, as_of DESC)
        UPDATE listing.listings l SET price_eur_minor = round(l.price_amount * latest.rate)::bigint
          FROM latest WHERE latest.base = l.price_currency AND l.price_currency <> 'EUR' AND l.price_amount IS NOT NULL
           AND l.deleted_at IS NULL AND l.price_eur_minor IS DISTINCT FROM round(l.price_amount * latest.rate)::bigint
        RETURNING l.id, l.status""")
    for r in rows:
        if r["status"] in {"active", "reserved", "under_offer"}:
            await db.execute(conn, "INSERT INTO core.outbox_events (event_type, aggregate_type, aggregate_id, actor_kind) "
                                   "VALUES ('listing.updated', 'listing', :id, 'system')", {"id": r["id"]})
    return len(rows)
