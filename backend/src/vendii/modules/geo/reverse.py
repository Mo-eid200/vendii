"""Street name for a point on the map (reverse geocoding), from OpenStreetMap's Nominatim.

Used when the site runs without Google Maps (or Google refuses the key). Requests go through the API so
they carry VENDII's identity, are rate limited, and each spot is cached for a month (Nominatim's policy).
"""

from __future__ import annotations

import contextlib
import json
from typing import Any

from vendii.core.logging import log

NOMINATIM = "https://nominatim.openstreetmap.org/reverse"
USER_AGENT = "VENDII/1.0 (+https://vendii.net; support@vendii.net)"
CACHE_S = 30 * 24 * 3600


def street_from(address: dict[str, Any]) -> dict[str, str | None]:
    road = address.get("road") or address.get("pedestrian") or address.get("street") or address.get("footway")
    number = address.get("house_number")
    area = address.get("neighbourhood") or address.get("suburb") or address.get("quarter") or address.get("city_district")
    city = address.get("city") or address.get("town") or address.get("village")
    return {"street": " ".join(x for x in (road, number) if x) or None, "area": area, "city": city}


async def reverse(lat: float, lng: float, language: str) -> dict[str, str | None]:
    import httpx

    from vendii.core.redis import redis

    key = f"geo:rev:{round(lat, 5)}:{round(lng, 5)}:{language}"
    try:
        hit = await redis().get(key)
        if hit:
            cached: dict[str, str | None] = json.loads(hit)
            return cached
    except Exception:  # the cache is a bonus
        pass
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(6.0, connect=3.0), headers={"User-Agent": USER_AGENT}) as client:
            r = await client.get(NOMINATIM, params={"format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lng:.6f}", "zoom": 18,
                                                    "addressdetails": 1, "accept-language": f"{language},en"})
        r.raise_for_status()
        out = street_from(r.json().get("address") or {})
    except Exception as exc:
        log.info(f"reverse_geocode_failed reason={exc}")
        return {"street": None, "area": None, "city": None}
    with contextlib.suppress(Exception):
        await redis().set(key, json.dumps(out), ex=CACHE_S)
    return out
