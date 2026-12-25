"""Countries and the location hierarchy (country > region > city > district > area > neighborhood)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Query
from sqlalchemy.exc import DBAPIError

from vendii.core import db
from vendii.core.deps import Ctx, limit
from vendii.core.errors import NotFound
from vendii.core.i18n import pick

router = APIRouter(tags=["geo"])


def _loc(row: dict[str, Any], locale: str) -> dict[str, Any]:
    return {"id": row["id"], "path": row["path"], "level": row["level"], "name": pick(row["name_i18n"], locale),
            "name_i18n": row["name_i18n"], "parent_id": row["parent_id"], "is_popular": row["is_popular"],
            "lat": row.get("lat"), "lng": row.get("lng")}


@router.get("/v1/geo/countries")
async def countries(ctx: Ctx) -> list[dict[str, Any]]:
    async with db.read_only() as conn:
        rows = await db.fetch_all(conn, "SELECT code, name_i18n, default_currency, default_locale, supported_locales, "
                                        "phone_prefix, area_unit, distance_unit, timezone FROM geo.countries "
                                        "WHERE is_active ORDER BY code")
    return [{**r, "name": pick(r["name_i18n"], ctx.actor.locale)} for r in rows]


@router.get("/v1/geo/country")
async def current_country(ctx: Ctx) -> dict[str, Any]:
    """The country this request is about (?country=, the X-Country header the web app sends, or the default): what
    pages need to show it right, such as its currency, time zone and units."""
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, "SELECT code, name_i18n, default_currency, default_locale, phone_prefix, "
                                       "area_unit, distance_unit, timezone FROM geo.countries WHERE code = :c",
                                 {"c": ctx.country})
        if row is None:
            raise NotFound("country not found")
    return {**row, "name": pick(row["name_i18n"], ctx.actor.locale), "center": await _country_center(ctx.country)}


async def _country_center(country: str) -> dict[str, float] | None:
    """Where a map of the country opens when there is nothing on it yet: the middle of its cities. A database without
    PostGIS (test setups) has no answer, and the page then keeps its own default."""
    try:
        async with db.read_only() as conn:
            mid = await db.fetch_one(conn, """
                SELECT ST_Y(ST_Centroid(ST_Collect(centroid::geometry))) AS lat,
                       ST_X(ST_Centroid(ST_Collect(centroid::geometry))) AS lng
                  FROM geo.locations
                 WHERE country_code = :c AND level = 'city' AND is_active AND centroid IS NOT NULL""", {"c": country})
            if not mid or mid["lat"] is None:
                # Cities without map points yet: the middle of the live listings' public pins instead.
                mid = await db.fetch_one(conn, """
                    SELECT ST_Y(ST_Centroid(ST_Collect(public_point::geometry))) AS lat,
                           ST_X(ST_Centroid(ST_Collect(public_point::geometry))) AS lng
                      FROM listing.listings
                     WHERE country_code = :c AND status = 'active' AND deleted_at IS NULL
                       AND public_point IS NOT NULL""", {"c": country})
    except DBAPIError:
        return None
    return {"lat": round(float(mid["lat"]), 5), "lng": round(float(mid["lng"]), 5)} if mid and mid["lat"] is not None else None


@router.get("/v1/geo/locations")
async def locations(
    ctx: Ctx,
    country: Annotated[str | None, Query(pattern=r"^[A-Z]{2}$")] = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    parent_id: uuid.UUID | None = None,
    popular: bool = False,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[dict[str, Any]]:
    """Autocomplete. Matches localized names, aliases ("Bllok", "Tirona") and typos (trigram)."""
    where = ["l.country_code = :c", "l.is_active"]
    params: dict[str, Any] = {"c": country or ctx.country, "limit": limit}
    order = "l.sort_order, l.path"
    if parent_id:
        where.append("l.parent_id = :p")
        params["p"] = parent_id
    elif not q:
        where.append("l.level IN ('region','city')" if not popular else "l.is_popular")
    if q:
        params["q"] = q.strip().lower()
        where.append(
            "(EXISTS (SELECT 1 FROM jsonb_each_text(l.name_i18n) n "
            "         WHERE core.immutable_unaccent(lower(n.value)) LIKE core.immutable_unaccent(:q) || '%'"
            "            OR similarity(core.immutable_unaccent(lower(n.value)), core.immutable_unaccent(:q)) > 0.35)"
            " OR EXISTS (SELECT 1 FROM unnest(l.aliases) a WHERE lower(a) LIKE :q || '%'))"
        )
        order = "CASE l.level WHEN 'city' THEN 0 WHEN 'neighborhood' THEN 1 ELSE 2 END, l.is_popular DESC, l.path"
    async with db.read_only() as conn:
        rows = await db.fetch_all(
            conn,
            f"SELECT l.id, l.path::text AS path, l.level, l.name_i18n, l.parent_id, l.is_popular, "
            f"ST_Y(l.centroid::geometry) AS lat, ST_X(l.centroid::geometry) AS lng "
            f"FROM geo.locations l WHERE {' AND '.join(where)} ORDER BY {order} LIMIT :limit",
            params,
        )
    return [_loc(r, ctx.actor.locale) for r in rows]


@router.get("/v1/geo/locations/{location_id}")
async def location(location_id: uuid.UUID, ctx: Ctx) -> dict[str, Any]:
    async with db.read_only() as conn:
        row = await db.fetch_one(conn, "SELECT id, path::text AS path, level, name_i18n, parent_id, is_popular, "
                                       "ST_Y(centroid::geometry) AS lat, ST_X(centroid::geometry) AS lng "
                                       "FROM geo.locations WHERE id = :id", {"id": location_id})
        if row is None:
            raise NotFound("location not found")
        trail = await db.fetch_all(
            conn, "SELECT id, path::text AS path, level, name_i18n, parent_id, is_popular FROM geo.locations "
                  "WHERE country_code = (SELECT country_code FROM geo.locations WHERE id = :id) "
                  "AND path @> (SELECT path FROM geo.locations WHERE id = :id) ORDER BY nlevel(path)",
            {"id": location_id})
    return {**_loc(row, ctx.actor.locale), "breadcrumb": [_loc(t, ctx.actor.locale) for t in trail]}


@router.get("/v1/listings/{listing_id}/nearby")
async def listing_nearby(listing_id: uuid.UUID) -> dict[str, Any]:
    """Closest transport stops, schools, hospitals, pharmacies, shops and parks around a listing's public point."""
    from vendii.modules.geo import nearby

    return await nearby.for_listing(listing_id)


@router.get("/v1/geo/resolve-link", dependencies=[limit("maplink", per_ip=30, window_s=60)])
async def resolve_link(ctx: Ctx, url: Annotated[str, Query(min_length=8, max_length=2000)]) -> dict[str, float]:
    """Pin a pasted map link, including Google short links, which only reveal the place after a redirect."""
    from vendii.modules.geo.maplink import resolve

    lat, lng = await resolve(url)
    return {"lat": lat, "lng": lng}


@router.get("/v1/geo/reverse", dependencies=[limit("georev", per_ip=60, window_s=60)])
async def reverse_geocode(ctx: Ctx, lat: Annotated[float, Query(ge=-90, le=90)],
                          lng: Annotated[float, Query(ge=-180, le=180)]) -> dict[str, str | None]:
    """The street at a point on the map, so the seller doesn't have to type it."""
    from vendii.modules.geo.reverse import reverse

    return await reverse(lat, lng, ctx.actor.locale)
