"""Which country a request is about, and per-country facts (phone prefix, currency, locale).

Resolution order: explicit ?country= query param, then the X-Country header the web app sends
(derived from the domain or the /xx/ path), then the configured default. Only active countries
are accepted, so a draft country is invisible to the public until it is launched.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from vendii.core import db

_TTL = 60.0
_cache: tuple[float, dict[str, "CountryInfo"]] | None = None


@dataclass(frozen=True)
class CountryInfo:
    code: str
    default_currency: str
    default_locale: str
    supported_locales: tuple[str, ...]
    phone_prefix: str
    trunk_prefix: str
    area_unit: str
    distance_unit: str
    timezone: str
    is_active: bool
    launch_status: str
    domain: str | None
    vat_rate_bps: int
    whatsapp_locale: str | None


async def countries(force: bool = False) -> dict[str, CountryInfo]:
    global _cache
    if not force and _cache and time.monotonic() - _cache[0] < _TTL:
        return _cache[1]
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, "SELECT code, default_currency, default_locale, supported_locales, phone_prefix, "
                                        "trunk_prefix, area_unit, distance_unit, timezone, is_active, launch_status, "
                                        "domain, vat_rate_bps, whatsapp_locale FROM geo.countries")
    info = {r["code"]: _info(r) for r in rows}
    _cache = (time.monotonic(), info)
    return info


def _info(r: dict[str, Any]) -> CountryInfo:
    return CountryInfo(
        code=r["code"], default_currency=r["default_currency"], default_locale=r["default_locale"],
        supported_locales=tuple(r["supported_locales"] or ()), phone_prefix=r["phone_prefix"],
        trunk_prefix=r["trunk_prefix"] or "", area_unit=r["area_unit"], distance_unit=r["distance_unit"],
        timezone=r["timezone"], is_active=r["is_active"], launch_status=r["launch_status"], domain=r["domain"],
        vat_rate_bps=r["vat_rate_bps"], whatsapp_locale=r["whatsapp_locale"])


def invalidate() -> None:
    global _cache
    _cache = None


def pick_country(candidates: list[str | None], known: dict[str, CountryInfo], default: str) -> str:
    """First candidate that is an active country; otherwise the default (pure, for tests)."""
    for c in candidates:
        if c:
            code = c.strip().upper()[:2]
            info = known.get(code)
            if info and info.is_active:
                return code
    return default
