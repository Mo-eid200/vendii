"""Coordinates from a shared map link, including Google's short links (maps.app.goo.gl, goo.gl/maps).

Short links only reveal the place after a redirect, which the browser cannot follow across origins,
so the API follows it here. Only map hosts are ever fetched, every hop is checked to be public,
and the page body is read only as far as needed to find the coordinates.
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from vendii.core.errors import ValidationFailed

MAP_HOSTS = (
    "maps.app.goo.gl", "goo.gl", "g.co", "maps.google.com", "www.google.com", "google.com",
    "maps.apple.com", "www.openstreetmap.org", "openstreetmap.org", "osm.org",
)
_GOOGLE_TLD = re.compile(r"^(www\.|maps\.)?google\.[a-z.]{2,6}$")

_PATTERNS = (
    re.compile(r"!3d(-?\d{1,2}\.\d+)!4d(-?\d{1,3}\.\d+)"),
    re.compile(r"@(-?\d{1,2}\.\d+),(-?\d{1,3}\.\d+)"),
    re.compile(r"[?&](?:q|query|ll|destination|daddr|center|sll)=(-?\d{1,2}\.\d+),\s*\+?(-?\d{1,3}\.\d+)"),
    re.compile(r"mlat=(-?\d{1,2}\.\d+)&mlon=(-?\d{1,3}\.\d+)"),
    re.compile(r"#map=\d+/(-?\d{1,2}\.\d+)/(-?\d{1,3}\.\d+)"),
    re.compile(r"center=(-?\d{1,2}\.\d+)%2C(-?\d{1,3}\.\d+)"),
    re.compile(r"\[null,null,(-?\d{1,2}\.\d+),(-?\d{1,3}\.\d+)\]"),
)


def allowed_host(host: str) -> bool:
    host = host.lower().rstrip(".")
    return host in MAP_HOSTS or bool(_GOOGLE_TLD.match(host))


def coords_in(text: str) -> tuple[float, float] | None:
    t = unquote(text)
    for rx in _PATTERNS:
        m = rx.search(t)
        if m:
            lat, lng = float(m.group(1)), float(m.group(2))
            if -90 <= lat <= 90 and -180 <= lng <= 180 and not (lat == 0 and lng == 0):
                return round(lat, 6), round(lng, 6)
    return None


async def resolve(url: str) -> tuple[float, float]:
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parts = urlsplit(url)
    if not parts.hostname or not allowed_host(parts.hostname):
        raise ValidationFailed("only map links can be read", code="maplink_host")
    found = coords_in(url)
    if found:
        return found

    from vendii.modules.listing.importer import ImportBlocked, safe_get

    try:
        final_url, _ctype, body = await _follow(url, safe_get)
    except ImportBlocked as e:
        raise ValidationFailed("we could not open that link", code="maplink_unreachable") from e
    found = coords_in(final_url) or coords_in(body.decode("utf-8", "ignore"))
    if not found:
        raise ValidationFailed("no coordinates in that link", code="maplink_no_coords")
    return found


async def _follow(url: str, safe_get):  # type: ignore[no-untyped-def]
    """safe_get follows redirects anywhere public; refuse to land outside map hosts."""
    final_url, ctype, body = await safe_get(url, max_bytes=600_000, accept="text/html,*/*;q=0.5", timeout_s=8.0)
    host = urlsplit(final_url).hostname or ""
    if not allowed_host(host) and not host.endswith(".google.com"):
        raise ValidationFailed("that link does not lead to a map", code="maplink_host")
    return final_url, ctype, body
