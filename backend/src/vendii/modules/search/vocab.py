"""The words the query parser needs for one country: place names (every language + aliases), makes, models."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from vendii.core import db
from vendii.modules.ai.query_parser import ParsedQuery, fold, parse

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncConnection

_TTL = 300.0
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


async def vocabulary(conn: AsyncConnection, country: str) -> dict[str, Any]:
    hit = _cache.get(country)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    locs = await db.fetch_all(conn, "SELECT path::text AS path, name_i18n, aliases FROM geo.locations "
                                    "WHERE country_code = :c AND is_active", {"c": country})
    opts = await db.fetch_all(
        conn, "SELECT a.key, o.value_key, p.value_key AS parent FROM catalog.attribute_options o "
              "JOIN catalog.attribute_definitions a ON a.id = o.attribute_id "
              "LEFT JOIN catalog.attribute_options p ON p.id = o.parent_option_id "
              "WHERE a.key IN ('make','model') AND o.is_active")
    vocab = {
        "locations": [{"path": r["path"], "names": [fold(n) for n in r["name_i18n"].values()] + [fold(a) for a in r["aliases"]]}
                      for r in locs],
        "makes": [o["value_key"] for o in opts if o["key"] == "make"],
        "models": {o["value_key"]: o["parent"] for o in opts if o["key"] == "model"},
    }
    _cache[country] = (time.monotonic(), vocab)
    return vocab


async def parse_for(conn: AsyncConnection, country: str, text: str) -> ParsedQuery:
    v = await vocabulary(conn, country)
    return parse(text, locations=v["locations"], makes=v["makes"], models=v["models"])
