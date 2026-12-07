"""What is near a listing: the closest transport stops, schools, hospitals, pharmacies, shops and parks.

Places come from geo.points_of_interest. Where the table has nothing around a listing yet, they are fetched
once from OpenStreetMap (Overpass API) and stored, so every later listing in that area is answered from the
database. The result per listing is cached in listing.nearby and recomputed when the public point moves.

Only the listing's PUBLIC point is used (the one already shown on its map), so nothing here can reveal an
address the seller chose to keep approximate.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from typing import Any

import httpx

from vendii.core import db
from vendii.core.logging import log
from vendii.core.platform_settings import setting, setting_int

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
WALK_M_PER_MIN = 80  # ~4.8 km/h
PER_KIND = 2         # closest places shown per kind
MAX_AGE_DAYS = 30

# Our kind -> Overpass tag filters. Order = order shown on the page (transport first).
KINDS: dict[str, list[str]] = {
    "bus_stop": ['node["highway"="bus_stop"]', 'node["public_transport"="platform"]["bus"="yes"]'],
    "train_station": ['node["railway"="station"]', 'node["railway"="halt"]', 'node["railway"="tram_stop"]'],
    "school": ['nwr["amenity"="school"]', 'nwr["amenity"="kindergarten"]', 'nwr["amenity"="university"]'],
    "hospital": ['nwr["amenity"="hospital"]', 'nwr["amenity"="clinic"]'],
    "pharmacy": ['node["amenity"="pharmacy"]'],
    "supermarket": ['nwr["shop"="supermarket"]', 'nwr["shop"="convenience"]'],
    "park": ['nwr["leisure"="park"]'],
    "gym": ['nwr["leisure"="fitness_centre"]'],
}
SECTORS_WITH_NEARBY = {"real_estate"}


def _hash(lat: float, lng: float) -> str:
    return hashlib.sha1(f"{lat:.5f},{lng:.5f}".encode()).hexdigest()[:16]  # noqa: S324 - cache key, not security


def _distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)))


def _overpass_query(lat: float, lng: float, radius_m: int) -> str:
    parts = [f"{f}(around:{radius_m},{lat},{lng});" for filters in KINDS.values() for f in filters]
    return f"[out:json][timeout:20];({''.join(parts)});out center 400;"


def _kind_of(tags: dict[str, str]) -> str | None:
    if tags.get("highway") == "bus_stop" or (tags.get("public_transport") == "platform" and tags.get("bus") == "yes"):
        return "bus_stop"
    if tags.get("railway") in {"station", "halt", "tram_stop"}:
        return "train_station"
    amenity, shop, leisure = tags.get("amenity"), tags.get("shop"), tags.get("leisure")
    if amenity in {"school", "kindergarten", "university"}:
        return "school"
    if amenity in {"hospital", "clinic"}:
        return "hospital"
    if amenity == "pharmacy":
        return "pharmacy"
    if shop in {"supermarket", "convenience"}:
        return "supermarket"
    if leisure == "park":
        return "park"
    if leisure == "fitness_centre":
        return "gym"
    return None


async def fetch_osm(lat: float, lng: float, radius_m: int, *, locale_names: tuple[str, ...] = ("sq", "en")) -> list[dict[str, Any]]:
    """Places around a point from OpenStreetMap. Network errors return [] (the page then shows no list)."""
    try:
        async with httpx.AsyncClient(timeout=25, headers={"User-Agent": "VENDII/1.0 (+https://vendii.net)"}) as client:
            res = await client.post(OVERPASS_URL, data={"data": _overpass_query(lat, lng, radius_m)})
            res.raise_for_status()
            elements = res.json().get("elements", [])
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("nearby_osm_failed", error=str(exc))
        return []
    out: list[dict[str, Any]] = []
    for el in elements:
        tags = el.get("tags") or {}
        kind = _kind_of(tags)
        plat = el.get("lat") or (el.get("center") or {}).get("lat")
        plng = el.get("lon") or (el.get("center") or {}).get("lon")
        if not kind or plat is None or plng is None:
            continue
        name = next((tags[f"name:{lc}"] for lc in locale_names if tags.get(f"name:{lc}")), None) or tags.get("name")
        if not name and kind not in {"bus_stop"}:
            continue  # an unnamed school or shop is not useful to show
        out.append({"kind": kind, "name": name or "", "lat": float(plat), "lng": float(plng),
                    "ref": f"{el.get('type', 'node')}/{el.get('id')}"})
    return out


async def _store(country: str, places: list[dict[str, Any]]) -> None:
    if not places:
        return
    async with db.transaction() as conn:
        for p in places:
            await db.execute(
                conn,
                "INSERT INTO geo.points_of_interest (country_code, kind, name, point, source, source_ref) "
                "VALUES (:c, :k, :n, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography, 'osm', :r) "
                "ON CONFLICT (source, source_ref) WHERE source_ref IS NOT NULL DO UPDATE SET name = EXCLUDED.name, "
                "kind = EXCLUDED.kind, point = EXCLUDED.point, updated_at = now()",
                {"c": country, "k": p["kind"], "n": p["name"], "lng": p["lng"], "lat": p["lat"], "r": p["ref"]},
            )


async def _closest(lat: float, lng: float, radius_m: int) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn,
            "SELECT kind, name, ST_Y(point::geometry) AS lat, ST_X(point::geometry) AS lng, "
            "round(ST_Distance(point, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography))::int AS d, "
            "row_number() OVER (PARTITION BY kind ORDER BY point <-> ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography) AS rn "
            "FROM geo.points_of_interest WHERE ST_DWithin(point, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography, :r) "
            "AND kind = ANY(:kinds)",
            {"lat": lat, "lng": lng, "r": radius_m, "kinds": list(KINDS)},
        )
    order = {k: i for i, k in enumerate(KINDS)}
    items = [{"kind": r["kind"], "name": r["name"], "distance_m": r["d"], "walk_min": max(1, round(r["d"] / WALK_M_PER_MIN)),
              "lat": r["lat"], "lng": r["lng"]} for r in rows if r["rn"] <= PER_KIND]
    return sorted(items, key=lambda i: (order.get(i["kind"], 99), i["distance_m"]))


async def for_listing(listing_id: uuid.UUID, *, refresh: bool = False) -> dict[str, Any]:
    """Nearby places for a listing's public point. Cached; fetched from OSM only where the area is empty."""
    async with db.read_only() as conn:
        row = await db.fetch_one(
            conn,
            "SELECT l.sector_key, l.country_code, ST_Y(l.public_point::geometry) AS lat, ST_X(l.public_point::geometry) AS lng, "
            "n.point_hash, n.items, n.computed_at > now() - make_interval(days => :age) AS fresh "
            "FROM listing.listings l LEFT JOIN listing.nearby n ON n.listing_id = l.id WHERE l.id = :id AND l.deleted_at IS NULL "
            "AND l.status IN ('active','reserved','under_offer','paused','pending_review','draft')",
            {"id": listing_id, "age": MAX_AGE_DAYS},
        )
        if row is None or row["lat"] is None or row["sector_key"] not in SECTORS_WITH_NEARBY:
            return {"items": [], "lat": None, "lng": None}
        radius = await setting_int(conn, "nearby.radius_m", 1500, lo=300, hi=5000)
        osm_on = str(await setting(conn, "nearby.osm_enabled", True)).lower() not in {"false", "0", "no"}
    lat, lng, h = float(row["lat"]), float(row["lng"]), _hash(float(row["lat"]), float(row["lng"]))
    if not refresh and row["point_hash"] == h and row["fresh"]:
        return {"items": row["items"], "lat": lat, "lng": lng}

    items = await _closest(lat, lng, radius)
    missing_transport = not any(i["kind"] in {"bus_stop", "train_station"} for i in items)
    if osm_on and (missing_transport or len({i["kind"] for i in items}) < 3):
        await _store(row["country_code"], await fetch_osm(lat, lng, radius))
        items = await _closest(lat, lng, radius)
    async with db.transaction() as conn:
        await db.execute(
            conn,
            "INSERT INTO listing.nearby (listing_id, point_hash, items, computed_at) VALUES (:id, :h, CAST(:i AS jsonb), now()) "
            "ON CONFLICT (listing_id) DO UPDATE SET point_hash = EXCLUDED.point_hash, items = EXCLUDED.items, computed_at = now()",
            {"id": listing_id, "h": h, "i": json.dumps(items)},
        )
    return {"items": items, "lat": lat, "lng": lng}
